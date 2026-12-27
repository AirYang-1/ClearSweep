using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using Microsoft.Win32.SafeHandles;

namespace ClearSweep
{
    // Model weights are never loaded or executed. Only small index files and
    // Ollama manifests are parsed, with file/byte limits for the whole scan.
    internal sealed class ModelReview
    {
        internal const string Protected="模型、分片或模型库文件，请在 AI 模型中核对";
        const string Partial="模型引用未核实，保留文件";
        const string Shared="多个引用或硬链接共用文件，仅供查看";
        const string Split="模型分片需要整组保留";
        const string Library="模型库由原应用管理，按文件标识去重";
        const string Unknown="未匹配清单的数据块，保留在库中";
        const int MaxFamilies=2500, MaxItems=25000, MaxComponents=4096, Preview=48;
        static readonly StringComparer Names=StringComparer.OrdinalIgnoreCase;
        static readonly string[] ComfyTypes={"checkpoints","loras","embeddings","vae","diffusion_models","unet","text_encoders","clip","controlnet","upscale_models"};
        static readonly string[] Weights={".safetensors",".gguf",".ckpt",".pt",".pth",".bin",".onnx",".sft"};
        static readonly Regex Part=new Regex(@"^(.+?)[._-](\d{1,6})-of-(\d{1,6})(\.[a-z0-9]+)$",
            RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
        static readonly Regex PossiblePart=new Regex(@"(?:[._-][0-9]+-of-|[._-](?:part|shard)[._-]?[0-9]+|[._-][0-9]{5,})(?:.*)$",
            RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
        static readonly Regex Digest=new Regex(@"\Asha256:[a-f0-9]{64}\z",RegexOptions.CultureInvariant);
        static readonly JavaScriptSerializer Json=new JavaScriptSerializer{MaxJsonLength=2*1024*1024,RecursionLimit=14};

        internal sealed class Component {
            public string name;
            public long bytes;
            public int references;
            public bool shared;
        }
        internal sealed class Detail {
            public string provider,kind,family;
            public int files,missing,expected,shards,snapshots,sharedFiles;
            public long counted,sharedBytes,bytes;
            public bool incomplete;
            public List<Component> members=new List<Component>();
        }
        sealed class DataFile {
            public string Id,Path;
            public long Bytes;
            public uint Links;
            public int References;
        }
        sealed class Family {
            public string Path,App;
            public bool File,Candidate;
            public readonly Detail Info = new Detail();
            public readonly Dictionary<string,DataFile> Data=new Dictionary<string,DataFile>();
            public void Add(DataFile part) {
                if(part==null){Info.missing++;Info.incomplete=true;return;}
                if(Data.ContainsKey(part.Id))return;
                Data.Add(part.Id,part);
                ++part.References;
            }
        }
        readonly CacheReview.Coverage coverage;
        readonly List<Family> groups=new List<Family>();
        readonly Dictionary<string,DataFile> files=new Dictionary<string,DataFile>();
        int gapCount;
        readonly HashSet<string> reported=new HashSet<string>(Names);
        readonly string hub,ollama;
        int remaining=MaxItems,metadataBudget=16*1024*1024,referenceBudget=MaxItems;
        bool stopped,capped,uncertainReferences;
        bool Interrupted {
            get {
                if(coverage.scan!=null&&coverage.scan.Cancelled)stopped=true;
                return stopped;
            }
        }
        void CountReferences(int count) {
            if(count>referenceBudget)throw new IOException();
            referenceBudget-=count;
        }
        ModelReview(CacheReview.Coverage c,string home) {
            coverage=c;
            ollama=Resolve("OLLAMA_MODELS",Path.Combine(home,".ollama","models"));
            hub=Resolve("HF_HUB_CACHE",Path.Combine(Resolve("HF_HOME",Path.Combine(home,".cache","huggingface")),"hub"));
        }
        static string Resolve(string key,string fallback) {
            string value=Environment.GetEnvironmentVariable(key);
            try {
                if(Util.LocalPath(value)&&value.IndexOf(':',2)<0) {
                    var path=Util.Full(value);
                    if(path.Length>3)return path;
                }
            } catch(ArgumentException){}catch(IOException){}catch(NotSupportedException){}
            return fallback;
        }
        internal static bool IsModelPath(string path) {
            string file=Path.GetFileName(path),ext=Path.GetExtension(path);
            if(new[]{".safetensors",".gguf",".ckpt",".onnx",".sft"}.Contains(ext,Names)||
               file.EndsWith(".safetensors.index.json",StringComparison.OrdinalIgnoreCase)||
               (Weights.Contains(ext,Names)&&PossiblePart.IsMatch(file)))return true;
            string home=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            string hf=Resolve("HF_HUB_CACHE",Path.Combine(Resolve("HF_HOME",Path.Combine(home,".cache","huggingface")),"hub"));
            if(Util.Under(path,hf)||Util.Under(path,Resolve("OLLAMA_MODELS",Path.Combine(home,".ollama","models"))))return true;
            string[] parts=path.Replace('/','\\').Split('\\');
            for(int i=1;i<parts.Length-1;++i)
                if(parts[i].StartsWith("models--",StringComparison.OrdinalIgnoreCase)||
                   (Names.Equals(parts[i-1],"models")&&(ComfyTypes.Contains(parts[i],Names)||
                       Names.Equals(parts[i],"blobs")||Names.Equals(parts[i],"manifests"))))return true;
            return false;
        }
        void Gap(string app,string path,string reason,int max=0) {
            ++gapCount;
            if(reported.Count<64&&reported.Add(app+"|"+reason+"|"+path))
                coverage.Gap("models",app,path,reason,max);
        }
        bool LocalRoot(string path,string app) {
            try {
                if(Util.LocalPath(path)&&path.Length>3&&path.IndexOf(':',2)<0) {
                    var drive=new DriveInfo(Path.GetPathRoot(path));
                    if(drive.DriveType==DriveType.Fixed&&drive.IsReady)return true;
                }
            } catch(IOException){}catch(UnauthorizedAccessException){}catch(ArgumentException){}
            Gap(app,path,"仅支持本机固定磁盘");
            return false;
        }
        bool Step(string app,string root) {
            if(stopped||capped)return false;
            if(coverage.scan!=null&&!coverage.scan.Step()){stopped=true;return false;}
            if(remaining--<=0){Gap(app,root,"模型库项目上限",MaxItems);capped=true;return false;}
            return true;
        }
        Family NewGroup(string app,string provider,string kind,string title,string path,bool file) {
            if(groups.Count>=MaxFamilies) {
                Gap(app,file?System.IO.Path.GetDirectoryName(path):path,"模型族上限",MaxFamilies);
                stopped=true;
                return null;
            }
            var f=new Family(){App=app,Path=path,File=file};
            f.Info.provider=provider;f.Info.kind=kind;f.Info.family=title;
            groups.Add(f);
            return f;
        }
        DataFile ReadFile(string path,string app) {
            try {
                long bytes;uint links;
                var id=ReviewSnapshot.FileIdentity(path,out bytes,out links);
                DataFile file;
                if(files.TryGetValue(id,out file)) {
                    if(file.Bytes!=bytes||file.Links!=links)throw new IOException();
                    return file;
                }
                file=new DataFile{Path=path,Id=id,Bytes=bytes,Links=links};
                files[id]=file;
                return file;
            } catch(IOException){}catch(UnauthorizedAccessException){}
            Gap(app,path,"模型文件信息不完整");
            return null;
        }

        // Traverse only fixed local roots. Never descend through a reparse point.
        List<string> Walk(string root,string app,int depth,bool acceptSnapshotLinks=false) {
            var found=new List<string>();
            if(capped||!coverage.Available(root,"models",app))return found;
            var queue=new Queue<Tuple<string,int>>();
            queue.Enqueue(Tuple.Create(root,0));
            while(queue.Count!=0&&!stopped&&!capped) {
                var next=queue.Dequeue();
                try {
                    if(!Cleanup.AllowedPath(next.Item1)){Gap(app,next.Item1,"受保护路径，或路径经过链接");continue;}
                    foreach(var path in Directory.EnumerateFileSystemEntries(next.Item1)) {
                        if(!Step(app,root))break;
                        try {
                            if(coverage.exclusions.SkipsModelPath(path)) {
                                Gap(app,path,"命中路径排除规则");continue;
                            }
                            var attrs=File.GetAttributes(path);
                            if((attrs&(FileAttributes.ReparsePoint|FileAttributes.Offline|FileAttributes.System))!=0) {
                                if(acceptSnapshotLinks&&(attrs&(FileAttributes.ReparsePoint|FileAttributes.Directory|FileAttributes.Offline|FileAttributes.System))==FileAttributes.ReparsePoint)
                                    found.Add(path);
                                else Gap(app,path,"链接或脱机项目未计入");
                            } else if((attrs&FileAttributes.Directory)!=0) {
                                if(next.Item2<depth)queue.Enqueue(Tuple.Create(path,next.Item2+1));
                                else Gap(app,path,"模型目录层级上限",depth);
                            } else found.Add(path);
                        } catch(IOException){Gap(app,path,"目录读取不完整");}
                        catch(UnauthorizedAccessException){Gap(app,path,"没有目录读取权限");}
                        catch(ArgumentException){Gap(app,path,"目录读取不完整");}
                        catch(NotSupportedException){Gap(app,path,"目录读取不完整");}
                    }
                }catch(IOException){Gap(app,next.Item1,"目录读取不完整");}
                catch(UnauthorizedAccessException){Gap(app,next.Item1,"没有目录读取权限");}
            }
            found.Sort(Names);
            return found;
        }

        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
        static extern SafeFileHandle CreateFile(string path,uint access,FileShare share,IntPtr security,FileMode mode,uint flags,IntPtr template);
        [DllImport("kernel32.dll",SetLastError=true)]
        static extern bool DeviceIoControl(SafeFileHandle file,uint operation,IntPtr input,uint inBytes,
            byte[] output,uint outBytes,out uint read,IntPtr overlapped);
        const uint OpenLink=0x00200000;
        Dictionary<string,object> ReadIndex(string path) {
            if(!Cleanup.AllowedPath(path)||coverage.exclusions.BlocksPath(path))throw new IOException();
            using(var handle=CreateFile(path,0x80000000,FileShare.Read,IntPtr.Zero,FileMode.Open,OpenLink,IntPtr.Zero)) {
                if(handle.IsInvalid)throw new IOException();
                using(var stream=new FileStream(handle,FileAccess.Read)) {
                    if(stream.Length==0||stream.Length>Json.MaxJsonLength||stream.Length>metadataBudget)throw new IOException();
                    metadataBudget-=(int)stream.Length;
                    using(var reader=new StreamReader(stream,new UTF8Encoding(false,true),false)) {
                        var current=Json.Deserialize<Dictionary<string,object>>(reader.ReadToEnd().TrimStart('\uFEFF'));
                        if(current==null)throw new IOException();
                        return current;
                    }
                }
            }
        }
        static bool SafeLeaf(string name) {
            return !String.IsNullOrWhiteSpace(name)&&name!="."&&name!=".."&&name.Trim()==name&&
                   name.IndexOfAny(System.IO.Path.GetInvalidFileNameChars())<0&&!name.EndsWith(".");
        }
        // A symlink is a reference only when its lexical relative destination
        // matches a blob we already inspected. No file is opened via a link.
        internal static string LinkDestination(byte[] data,int length,string path,string blobs) {
            if(length>data.Length||length<20||BitConverter.ToUInt32(data,0)!=0xa000000c||
               BitConverter.ToUInt32(data,16)!=1||BitConverter.ToUInt16(data,4)+8!=length)return "";
            int start=20+BitConverter.ToUInt16(data,8),size=BitConverter.ToUInt16(data,10);
            if(start%2!=0||size%2!=0||size==0||start+size>length)return "";
            var relative=Encoding.Unicode.GetString(data,start,size).Replace('/','\\');
            if(relative.IndexOf(':')>=0||relative.IndexOf('\0')>=0||System.IO.Path.IsPathRooted(relative))return "";
            var destination=System.IO.Path.GetFullPath(System.IO.Path.Combine(System.IO.Path.GetDirectoryName(path),relative));
            return Names.Equals(System.IO.Path.GetDirectoryName(destination),blobs)?destination:"";
        }
        static string Link(string path,string blobs) {
            using(var handle=CreateFile(path,0x80,FileShare.ReadWrite|FileShare.Delete,IntPtr.Zero,FileMode.Open,OpenLink,IntPtr.Zero)) {
                byte[] data=new byte[16384];uint size;
                if(handle.IsInvalid||!DeviceIoControl(handle,0x900a8,IntPtr.Zero,0,data,(uint)data.Length,out size,IntPtr.Zero))return "";
                return LinkDestination(data,(int)size,path,blobs);
            }
        }

        static string DigestName(object item) {
            var block=item as Dictionary<string,object>;
            object value;
            if(block==null||!block.TryGetValue("digest",out value)||!(value is string)||!Digest.IsMatch((string)value))
                throw new IOException();
            return ((string)value).Replace(':','-');
        }
        void Ollama() {
            const string app="Ollama";
            if(!LocalRoot(ollama,app)||!coverage.Available(ollama,"models",app))return;
            var blobs=System.IO.Path.Combine(ollama,"blobs");
            var manifests=System.IO.Path.Combine(ollama,"manifests");
            var indexed=new Dictionary<string,DataFile>(Names);
            foreach(string path in Walk(blobs,app,0)) {
                if(Interrupted)return;
                indexed[Path.GetFileName(path)]=ReadFile(path,app);
            }
            foreach(string path in Walk(manifests,app,5)) {
                if(Interrupted)break;
                var name=path.Substring(manifests.Length+1).Replace('\\','/');
                int slash=name.LastIndexOf('/');
                if(slash>0)name=name.Substring(0,slash)+":"+name.Substring(slash+1);
                var family=NewGroup(app,"ollama","manifest",name,path,true);
                if(family==null)break;
                family.Add(ReadFile(path,app));
                try {
                    if(Weights.Contains(Path.GetExtension(path),Names))throw new IOException();
                    var manifest=ReadIndex(path);
                    object value;
                    var layers=manifest["layers"] as IList;
                    if(!Object.Equals(manifest["schemaVersion"],2)||layers==null||layers.Count>MaxComponents)throw new IOException();
                    var entries=new HashSet<string>(Names);
                    if(manifest.TryGetValue("config",out value)&&value!=null)entries.Add(DigestName(value));
                    foreach(var layer in layers) {
                        if(entries.Count>=MaxComponents)throw new IOException();
                        entries.Add(DigestName(layer));
                    }
                    if(entries.Count==0)throw new IOException();
                    CountReferences(entries.Count);
                    foreach(var refName in entries) {
                        DataFile file;
                        indexed.TryGetValue(refName,out file);
                        family.Add(file);
                    }
                } catch(Exception){family.Info.incomplete=true;}
                if(family.Info.incomplete)Gap(app,path,"模型清单损坏或缺少数据块");
            }
            if(Interrupted)return;
            Family unclaimed=null;
            foreach(var item in indexed.Values) {
                if(item==null||item.References!=0)continue;
                if(unclaimed==null)unclaimed=NewGroup(app,"ollama","unassigned","blobs",blobs,false);
                if(unclaimed==null)break;
                unclaimed.Add(item);
            }
        }
        // Validate numbered shards per snapshot, including multiple components
        // below the same snapshot. Never infer a complete set across revisions.
        static void SnapshotShards(Detail info,IEnumerable<string> paths) {
            var sets=new Dictionary<string,HashSet<int>>(Names);
            var expected=new Dictionary<string,int>(Names);
            foreach(var path in paths) {
                var part=Part.Match(Path.GetFileName(path));
                if(!part.Success)continue;
                string key=Path.Combine(Path.GetDirectoryName(path),part.Groups[1].Value+part.Groups[4].Value);
                int count=Int32.Parse(part.Groups[3].Value),number=Int32.Parse(part.Groups[2].Value);
                if(count>MaxComponents||number<1||number>count){info.incomplete=true;continue;}
                if(!sets.ContainsKey(key)) {
                    if(info.expected+count>MaxItems){info.incomplete=true;continue;}
                    sets[key]=new HashSet<int>();
                    expected[key]=count;
                    info.expected+=count;
                }
                if(count!=expected[key]||!sets[key].Add(number))info.incomplete=true;
                else ++info.shards;
            }
            info.missing+=info.expected-info.shards;
            info.incomplete|=info.missing!=0;
        }
        void HuggingFace() {
            const string app="Hugging Face";
            if(capped||!LocalRoot(hub,app))return;
            var dirs=coverage.Read(hub,"models",app,()=>Directory.EnumerateDirectories(hub,"models--*"),512,"模型库目录上限");
            foreach(string directory in dirs.OrderBy(n=>n,Names)) {
                if(Interrupted||capped)break;
                if(!coverage.Available(directory,"models",app))continue;
                string title=Path.GetFileName(directory).Substring("models--".Length).Replace("--","/");
                if(title.Length==0)title=Path.GetFileName(directory);
                var family=NewGroup(app,"hub","repository",title,directory,false);
                if(family==null)break;
                var snapshots=new HashSet<string>(Names);
                var blobs=Path.Combine(directory,"blobs");
                var links=new List<string>();
                var verified=new List<string>();
                var indexed=new Dictionary<string,DataFile>(Names);
                int start=gapCount;
                foreach(var path in Walk(directory,app,8,true)) {
                    if(Interrupted)break;
                    var parts=path.Substring(directory.Length+1).Split('\\');
                    bool inSnapshot=parts.Length>=3&&Names.Equals(parts[0],"snapshots");
                    if(inSnapshot)snapshots.Add(parts[1]);
                    try {
                        if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0) {
                            if(inSnapshot)links.Add(path);
                            else family.Info.incomplete=true;
                            continue;
                        }
                    } catch(Exception){family.Info.incomplete=true;continue;}
                    var file=ReadFile(path,app);
                    family.Add(file);
                    if(Names.Equals(Path.GetDirectoryName(path),blobs))indexed[path]=file;
                    if(inSnapshot&&file!=null)verified.Add(path);
                }
                var linked=new HashSet<string>(Names);
                foreach(var path in links) {
                    if(Interrupted)break;
                    try {
                        var target=Link(path,blobs);
                        DataFile file;
                        if(!indexed.TryGetValue(target,out file)||file==null)throw new IOException();
                        if(!linked.Add(target))++file.References;
                        verified.Add(path);
                    } catch(Exception){family.Info.incomplete=true;family.Info.missing++;}
                }
                SnapshotShards(family.Info,verified);
                family.Info.snapshots=snapshots.Count;
                if(family.Info.incomplete)Gap(app,directory,"快照链接或模型引用未核实");
                family.Info.incomplete|=gapCount!=start||stopped;
            }
        }

        static string Kind(string directory) {
            switch(directory.ToLowerInvariant()) {
                case "checkpoints":return "checkpoint";
                case "loras":return "lora";
                case "embeddings":return "embedding";
                case "vae":return "vae";
                case "diffusion_models":case "unet":return "diffusion";
                case "clip":case "text_encoders":return "encoder";
                case "controlnet":return "control";
                default:return "upscaler";
            }
        }
        static bool StandaloneName(string name) {
            return Names.Equals(Path.GetExtension(name),".safetensors")&&!PossiblePart.IsMatch(name);
        }
        HashSet<string> Targets(string index) {
            var map=ReadIndex(index)["weight_map"] as Dictionary<string,object>;
            if(map==null||map.Count==0||map.Count>65536)throw new IOException();
            var targets=new HashSet<string>(Names);
            foreach(var value in map.Values) {
                var name=value as string;
                if(!SafeLeaf(name)||!Weights.Contains(Path.GetExtension(name),Names))throw new IOException();
                targets.Add(name);
                if(targets.Count>MaxComponents)throw new IOException();
            }
            CountReferences(targets.Count);
            return targets;
        }
        void DirectoryGroups(string root,string kind,string dir,IEnumerable<string> paths) {
            const string app="ComfyUI";
            var indexed=new HashSet<string>(Names);
            var available=new Dictionary<string,DataFile>(Names);
            var indices=new List<string>();
            foreach(string path in paths) {
                if(Interrupted)return;
                string name=Path.GetFileName(path);
                if(name.EndsWith(".index.json",StringComparison.OrdinalIgnoreCase))indices.Add(path);
                else if(Weights.Contains(Path.GetExtension(name),Names)) {
                    if(available.ContainsKey(name)){uncertainReferences=true;Gap(app,path,"大小写冲突，引用未核实");continue;}
                    if(available.Count>=1500){uncertainReferences=true;Gap(app,dir,"匹配文件上限",1500);break;}
                    available.Add(name,ReadFile(path,app));
                }
            }
            foreach(var index in indices) {
                if(Interrupted)return;
                var family=NewGroup(app,"comfy",kind,Path.GetFileName(index).Length>11?Path.GetFileName(index).Substring(0,Path.GetFileName(index).Length-11):Path.GetFileName(index),index,true);
                if(family==null)return;
                family.Add(ReadFile(index,app));
                try {
                    var values=Targets(index);
                    family.Info.expected=values.Count;
                    foreach(var name in values) {
                        DataFile file;
                        available.TryGetValue(name,out file);
                        indexed.Add(name);
                        family.Add(file);
                        if(file!=null)family.Info.shards++;
                    }
                } catch(Exception){family.Info.incomplete=true;uncertainReferences=true;}
                if(family.Info.incomplete)Gap(app,index,"分片索引无效或引用缺失");
            }
            var segments=new Dictionary<string,Family>(Names);
            var numbers=new Dictionary<Family,HashSet<int>>();
            foreach(var pair in available.OrderBy(item=>item.Key,Names)) {
                if(Interrupted)return;
                string name=pair.Key;
                var item=pair.Value;
                if(indexed.Contains(name))continue;
                var part=Part.Match(name);
                if(part.Success) {
                    string title=part.Groups[1].Value+part.Groups[4].Value;
                    int number=Int32.Parse(part.Groups[2].Value),expected=Int32.Parse(part.Groups[3].Value);
                    Family family;
                    if(!segments.TryGetValue(title,out family)) {
                        family=NewGroup(app,"comfy",kind,title,Path.Combine(dir,name),true);
                        if(family==null)return;
                        segments.Add(title,family);
                        numbers[family]=new HashSet<int>();
                        family.Info.expected=expected;
                    }
                    if(number<1||number>expected||family.Info.expected!=expected||!numbers[family].Add(number))
                        family.Info.incomplete=true;
                    else if(item!=null)family.Info.shards++;
                    family.Add(item);
                } else {
                    var family=NewGroup(app,"comfy",kind,name,Path.Combine(dir,name),true);
                    if(family==null)return;
                    family.Add(item);
                    family.Candidate=Names.Equals(Path.GetDirectoryName(dir),root)&&ComfyTypes.Take(4).Contains(Path.GetFileName(dir),Names)
                        &&StandaloneName(name)&&item!=null&&item.Bytes>0;
                    if(PossiblePart.IsMatch(name)){family.Info.incomplete=true;Gap(app,family.Path,"分片索引无效或引用缺失");}
                }
            }
            foreach(var family in segments.Values) {
                var info=family.Info;
                info.missing=Math.Max(info.missing,info.expected-info.shards);
                info.incomplete|=info.expected==0||info.missing>0;
                if(info.incomplete)Gap(app,family.Path,"分片索引无效或引用缺失");
            }
        }
        void Comfy(string home,string custom) {
            const string app="ComfyUI";
            string root=Path.Combine(home,app,"models");
            if(!String.IsNullOrEmpty(custom)) {
                if(!Util.LocalPath(custom)||!Names.Equals(Path.GetFileName(custom),"models")||
                        !Names.Equals(Util.Full(custom),custom)) {
                    Gap(app,custom,"手选目录已不可用");return;
                }
                root=custom;
            }
            if(capped||!LocalRoot(root,app)||!coverage.Available(root,"models",app,!String.IsNullOrEmpty(custom)))return;
            int offset=groups.Count,prior=gapCount;
            bool overlap=Util.Under(root,hub)||Util.Under(root,ollama)||Util.Under(hub,root)||Util.Under(ollama,root);
            var all=Walk(root,app,6);
            uncertainReferences=gapCount!=prior;
            foreach(var dir in all.GroupBy(path=>Path.GetDirectoryName(path),Names)) {
                var segment=dir.Key.Length>root.Length?dir.Key.Substring(root.Length+1).Split('\\')[0]:"";
                if(!ComfyTypes.Contains(segment,Names)) {
                    if(dir.Any(path=>path.EndsWith(".index.json",StringComparison.OrdinalIgnoreCase))) {
                        uncertainReferences=true;
                        Gap(app,dir.Key,"模型引用超出已核验目录");
                    }
                    continue;
                }
                DirectoryGroups(root,Kind(segment),dir.Key,dir);
                if(stopped)break;
            }
            // A missing named shard does not itself make an unrelated file
            // unsafe. An unreadable/ambiguous index can refer to any candidate.
            bool unsafeScope=overlap||stopped||uncertainReferences;
            if(overlap)Gap(app,root,"模型库位置重叠");
            if(unsafeScope)foreach(var group in groups.Skip(offset))
                if(group.Candidate){group.Candidate=false;group.Info.incomplete=true;}
        }
        IEnumerable<CacheReview.Location> Result() {
            var counted=new HashSet<string>();
            int extraPreviews=10000;
            foreach(var g in groups) {
                var info=g.Info;
                info.files=g.Data.Count;
                foreach(var file in g.Data.Values) {
                    bool shared=file.References>1||file.Links>1;
                    info.bytes=checked(info.bytes+file.Bytes);
                    if(shared){info.sharedBytes+=file.Bytes;++info.sharedFiles;}
                    if(counted.Add(file.Id))info.counted+=file.Bytes;
                    if(info.members.Count==0||(info.members.Count<Preview&&extraPreviews>0)) {
                        if(info.members.Count>0)--extraPreviews;
                        info.members.Add(new Component{name=Path.GetFileName(info.provider=="comfy"&&info.files==1?g.Path:file.Path),bytes=file.Bytes,shared=shared,
                            references=Math.Max(file.References,(int)Math.Min(file.Links,Int32.MaxValue))});
                    }
                }
                info.incomplete|=stopped||capped;
                bool canOffer=g.Candidate&&!info.incomplete&&info.files==1&&info.sharedFiles==0;
                string note=info.incomplete?Partial:info.kind=="unassigned"?Unknown:
                    info.expected!=0?Split:info.sharedFiles!=0?Shared:
                    info.provider=="comfy"?"组合模型或附属文件，仅供审阅":Library;
                yield return new CacheReview.Location{App=g.App,Path=g.Path,Type=info.family,File=g.File,ReadOnly=!canOffer,
                    Process=canOffer?"python;pythonw;ComfyUI":"",Note=canOffer?null:note,Rule="models",Model=info};
            }
        }
        internal static IEnumerable<CacheReview.Location> Catalog(string home,string custom,CacheReview.Coverage coverage,bool measure) {
            var library=new ModelReview(coverage,home);
            if(measure) {
                if(coverage.scan!=null)coverage.scan.Begin("核对模型层与快照引用");
                library.Ollama();
                if(!library.stopped)library.HuggingFace();
            }
            if(!library.stopped) {
                if(coverage.scan!=null)coverage.scan.Begin("核对模型分片与共享文件");
                library.Comfy(home,custom);
            }
            return library.Result();
        }
        // Recheck the neighboring indices and the live link count in the Shell
        // callback. A new index can claim an unchanged, previously standalone file.
        internal static void VerifySingle(string path,ScanExclusions rules) {
            string name=Path.GetFileName(path),dir=Path.GetDirectoryName(path),root=Path.GetDirectoryName(dir);
            if(!StandaloneName(name)||!Util.LocalPath(path)||new DriveInfo(Path.GetPathRoot(path)).DriveType!=DriveType.Fixed||
               !ComfyTypes.Take(4).Contains(Path.GetFileName(dir),Names)||
               !Names.Equals(Path.GetFileName(root),"models")||!Cleanup.AllowedPath(path)||rules.BlocksPath(path))
                throw new IOException(Protected);
            var reader=new ModelReview(new CacheReview.Coverage(null,rules),Environment.GetFolderPath(Environment.SpecialFolder.UserProfile));
            int checkedCount=0;
            foreach(var index in Directory.EnumerateFiles(dir,"*.index.json")) {
                try {if(++checkedCount>MaxFamilies||reader.Targets(index).Contains(name))throw new IOException();}
                catch(Exception){throw new IOException(Protected);}
            }
            long bytes;uint links;
            ReviewSnapshot.FileIdentity(path,out bytes,out links);
            if(bytes==0||links!=1)throw new IOException(Protected);
        }
    }
}
