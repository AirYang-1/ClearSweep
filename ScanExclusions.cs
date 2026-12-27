using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;

namespace ClearSweep
{
    internal sealed class ScanExclusions
    {
        const int MaximumRules = 256;
        const string TransferFormat = "ClearSweep.Configuration";
        static readonly StringComparer Names = StringComparer.OrdinalIgnoreCase;
        static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 262144 };
        internal static string TestFile;
        static string StoragePath { get { return TestFile ?? Path.Combine(Util.DataRoot, "ScanExclusions.json"); } }

        sealed class Document
        {
            public int version { get; set; }
            public string[] paths { get; set; }
            public string[] keys { get; set; }
        }

        readonly HashSet<string> paths;
        readonly HashSet<string> keys;
        internal string PathRevision { get; private set; }

        ScanExclusions(IEnumerable<string> paths, IEnumerable<string> keys)
        {
            this.paths = new HashSet<string>(paths.Select(NormalizePath), Names);
            this.keys = new HashSet<string>(keys.Select(NormalizeKey), Names);
            if (this.paths.Count + this.keys.Count > MaximumRules)
                throw new IOException("排除规则最多保存 " + MaximumRules + " 项。");
            using (var hash=SHA256.Create())
                PathRevision=Convert.ToBase64String(hash.ComputeHash(Encoding.UTF8.GetBytes(
                    String.Join("\0",this.paths.OrderBy(p=>p,Names)).ToUpperInvariant())));
        }

        [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern uint GetLongPathName(string path, StringBuilder output, uint capacity);

        [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern uint QueryDosDevice(string name, StringBuilder output, uint capacity);

        internal static string NormalizePath(string input)
        {
            string path = (input ?? "").Trim().Trim('"').Replace('/', '\\');
            if (!Util.LocalPath(path) || path.IndexOf(':', 2) >= 0 ||
                path.IndexOfAny(new[]{'*', '?', '"', '<', '>', '|'}) >= 0)
                throw new ArgumentException("请输入本机的完整文件或目录路径。");
            path = Path.GetFullPath(path);
            var buffer = new StringBuilder(512);
            var drives = new HashSet<string>(Names);
            while (drives.Add(path.Substring(0, 2)) &&
                   QueryDosDevice(path.Substring(0, 2), buffer, (uint)buffer.Capacity) > 0) {
                string mapping = buffer.ToString().Split('\0')[0];
                if (!mapping.StartsWith(@"\??\", StringComparison.Ordinal) || !Util.LocalPath(mapping.Substring(4))) break;
                path = Path.GetFullPath(Path.Combine(mapping.Substring(4), path.Substring(3)));
            }
            var remainder = new Stack<string>();
            for (string current = path; current != null; current = Path.GetDirectoryName(current)) {
                uint length = GetLongPathName(current, buffer, (uint)buffer.Capacity);
                if (length > buffer.Capacity && length <= 32768) {
                    buffer.EnsureCapacity((int)length);
                    length = GetLongPathName(current, buffer, (uint)buffer.Capacity);
                }
                if (length > 0 && length < buffer.Capacity) {
                    path = remainder.Aggregate(buffer.ToString(), Path.Combine);
                    break;
                }
                string part = Path.GetFileName(current);
                if (part.Length > 0) remainder.Push(part);
            }
            return path.Length == Path.GetPathRoot(path).Length ? path : path.TrimEnd('\\');
        }

        internal static string NormalizeKey(string input){return NormalizeKey(input,false);}
        static string NormalizeKey(string input, bool registered)
        {
            string value = (input ?? "").Trim();
            value = Regex.Replace(value, @"\s+\[Registry(?:32|64)\]$", "", RegexOptions.IgnoreCase);
            int separator = value.IndexOf('\\');
            if (separator < 0) throw new ArgumentException("请输入 HKCU 或 HKLM 开头的完整登记路径。");
            string hive = value.Substring(0, separator).ToUpperInvariant();
            if (hive == "HKCU") hive = "HKEY_CURRENT_USER";
            if (hive == "HKLM") hive = "HKEY_LOCAL_MACHINE";
            string key = value.Substring(separator + 1).TrimEnd('\\');
            // The literal * class is a real file-association key. Accept it in
            // discovered registry paths only, never as a wildcard in user rules.
            const string allFiles=@"Software\Classes\*";
            bool literal=registered&&(key.Equals(allFiles,StringComparison.OrdinalIgnoreCase)||
                key.StartsWith(allFiles+@"\",StringComparison.OrdinalIgnoreCase));
            if ((hive != "HKEY_CURRENT_USER" && hive != "HKEY_LOCAL_MACHINE") ||
                key.Split('\\').Any(String.IsNullOrEmpty) || key.Any(Char.IsControl) ||
                key.IndexOfAny(new[]{'?', '/', '"'}) >= 0 || key.IndexOf('*',literal?allFiles.Length:0)>=0)
                throw new ArgumentException("请输入 HKCU 或 HKLM 开头的完整登记路径。");
            const string redirected = @"SOFTWARE\WOW6432Node";
            if (hive == "HKEY_LOCAL_MACHINE") {
                if (Names.Equals(key,redirected)) key = "SOFTWARE";
                else if (key.StartsWith(redirected+"\\",StringComparison.OrdinalIgnoreCase))
                    key = "SOFTWARE" + key.Substring(redirected.Length);
            }
            return hive + "\\" + key;
        }

        static bool Overlaps(HashSet<string> rules, string target)
        {
            return rules.Any(rule => Util.Under(target, rule) || Util.Under(rule, target));
        }

        public bool BlocksPath(string path)
        {
            return paths.Count != 0 && Overlaps(paths, NormalizePath(path));
        }

        public bool BlocksKey(string key)
        {
            return keys.Count != 0 && Overlaps(keys, NormalizeKey(key,true));
        }

        internal bool SkipsSearchPath(string path)
        {
            return paths.Any(rule => Util.Under(path,rule));
        }

        internal bool SkipsModelPath(string path)
        {
            return paths.Count!=0 && SkipsSearchPath(NormalizePath(path));
        }

        internal bool SkipsSearchKey(string key)
        {
            return keys.Any(rule => Util.Under(key,rule));
        }

        public void RequirePath(string path)
        {
            if (BlocksPath(path)) throw new IOException("该路径命中排除规则，或包含排除项：" + path);
        }

        public void RequireKey(string key)
        {
            if (BlocksKey(key)) throw new IOException("该登记命中排除规则，或包含排除项：" + key);
        }

        static T Locked<T>(Func<T> action)
        {
            using (var mutex = new Mutex(false, @"Local\ClearSweep.ScanExclusions")) {
                try {
                    if (!mutex.WaitOne(TimeSpan.FromSeconds(5)))
                        throw new IOException("排除规则正在使用，请稍后重试。");
                } catch (AbandonedMutexException) {}
                try { return action(); }
                finally { mutex.ReleaseMutex(); }
            }
        }

        public static T ProtectPath<T>(string path, Func<T> action)
        {
            return Locked(() => { Load().RequirePath(path); return action(); });
        }

        public static T ProtectKey<T>(string key, Func<T> action)
        {
            return Locked(() => { Load().RequireKey(key); return action(); });
        }

        public static ScanExclusions Load()
        {
            var file = StoragePath;
            try {
                if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("排除规则文件经过重解析点。");
                using (var stream = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete))
                using (var reader = new StreamReader(stream, new UTF8Encoding(false, true))) {
                    if (stream.Length > Json.MaxJsonLength) throw new IOException("排除规则文件过大。");
                    var document = Json.Deserialize<Document>(reader.ReadToEnd());
                    if (document == null || document.version != 1 || document.paths == null || document.keys == null)
                        throw new IOException("排除规则版本或格式无效。");
                    return new ScanExclusions(document.paths, document.keys);
                }
            } catch (FileNotFoundException) { return new ScanExclusions(new string[0], new string[0]); }
            catch (DirectoryNotFoundException) { return new ScanExclusions(new string[0], new string[0]); }
            catch (Exception error) {
                if (!(error is IOException || error is UnauthorizedAccessException ||
                    error is ArgumentException || error is InvalidOperationException)) throw;
                throw new IOException("无法读取排除规则。请核对 ScanExclusions.json。\n" + error.Message, error);
            }
        }

        public object Pack(string directory = null)
        {
            var pathRules=paths.OrderBy(x=>x,Names).ToArray();
            var keyRules=keys.OrderBy(x=>x,Names).ToArray();
            if (!String.IsNullOrEmpty(directory))
                return new {version=1, paths=pathRules, keys=keyRules, scope=paths.Count==0?directory:NormalizePath(directory)};
            return new {version=1, paths=pathRules, keys=keyRules};
        }

        public static object Change(string kind, string value, bool add)
        {
            if (kind!="path" && kind!="registry") throw new ArgumentException("排除规则类型无效。");
            string rule = kind=="path" ? NormalizePath(value) : NormalizeKey(value);
            if (add && kind=="path") RequireUnlinkedPath(rule, "请为链接选择实际文件或目录：");
            return Locked(() => {
                var active = Load();
                var target = kind=="path" ? active.paths : active.keys;
                bool changed = add ? target.Add(rule) : target.Remove(rule);
                if (active.paths.Count + active.keys.Count > MaximumRules)
                    throw new IOException("排除规则最多保存 " + MaximumRules + " 项。");
                if (changed) active.Save();
                return new {rules=active.Pack(), changed};
            });
        }

        static void RequireUnlinkedPath(string path, string message)
        {
            for (string current = path; current != null; current = Path.GetDirectoryName(current)) {
                var attributes = Util.AttributesOrMissing(current);
                if (attributes.HasValue && (attributes.Value & FileAttributes.ReparsePoint) != 0)
                    throw new IOException(message + current);
            }
        }

        static string TransferPath(string filename)
        {
            string path = NormalizePath(filename);
            if (!String.Equals(Path.GetExtension(path), ".json", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("请选择 JSON 配置文件。");
            return path;
        }

        public static object Export(string filename)
        {
            string destination = TransferPath(filename);
            if (Names.Equals(destination, NormalizePath(StoragePath)) ||
                Util.Under(destination, NormalizePath(Util.DataRoot)))
                throw new IOException("请选择 ClearSweep 用户数据目录之外的位置来保存配置。");
            RequireUnlinkedPath(destination, "请选择未经过链接的配置保存位置：");
            var active = Load();
            var scope = new {paths=active.paths.OrderBy(x=>x,Names).ToArray(),
                             keys=active.keys.OrderBy(x=>x,Names).ToArray()};
            WriteDocument(destination, new {format=TransferFormat, version=1, scanExclusions=scope});
            return new {count=scope.paths.Length + scope.keys.Length};
        }

        static object Field(Dictionary<string,object> document, string name)
        {
            object value;
            return document.TryGetValue(name, out value) ? value : null;
        }

        static string ReadTransfer(string filename)
        {
            using (var stream = new FileStream(filename, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (var reader = new StreamReader(stream, new UTF8Encoding(false, true))) {
                if (stream.Length > Json.MaxJsonLength) throw new IOException("配置文件过大。");
                return reader.ReadToEnd();
            }
        }

        static ScanExclusions ParseTransfer(string profile, out int count)
        {
            if (Encoding.UTF8.GetByteCount(profile) > Json.MaxJsonLength) throw new IOException("配置文件过大。");
            Dictionary<string,object> document;
            try { document = Json.DeserializeObject(profile) as Dictionary<string,object>; }
            catch (ArgumentException error) { throw new IOException("配置文件的 JSON 格式无效。", error); }
            catch (InvalidOperationException error) { throw new IOException("配置文件的 JSON 格式无效。", error); }
            if (document == null || document.Count != 3 || !Equals(Field(document,"format"), TransferFormat) ||
                !Equals(Field(document,"version"), 1))
                throw new IOException("配置文件类型或版本不受支持。请选择 ClearSweep 导出的扫描规则配置。");
            var scope = Field(document,"scanExclusions") as Dictionary<string,object>;
            var pathRules = scope == null ? null : Field(scope,"paths") as object[];
            var keyRules = scope == null ? null : Field(scope,"keys") as object[];
            if (scope == null || scope.Count != 2 || pathRules == null || keyRules == null ||
                pathRules.Any(rule=>!(rule is string)) || keyRules.Any(rule=>!(rule is string)))
                throw new IOException("配置须包含路径和注册表排除项列表，每条使用完整路径。");
            count = pathRules.Length + keyRules.Length;
            if (count > MaximumRules) throw new IOException("配置最多包含 " + MaximumRules + " 条排除规则。");
            return new ScanExclusions(pathRules.Cast<string>(), keyRules.Cast<string>());
        }

        public static object Import(string filename, bool apply, string expectedRevision = null, string profile = null,
                                    string selection = null, bool undo = false)
        {
            // A combined profile supplies only its selected rules, using the same v1 validation.
            if(undo && profile==null)throw new IOException("撤回排除项需要原操作记录。");
            string source = profile == null ? TransferPath(filename) : null;
            return Locked<object>(() => {
                var active = Load();
                int count;
                var incoming = ParseTransfer(profile ?? ReadTransfer(source), out count);
                // Exact matches only when withdrawing protection. A replacement
                // with different spelling must be reviewed rather than removed.
                var newPaths = (undo ? incoming.paths.Intersect(active.paths,StringComparer.Ordinal)
                                     : incoming.paths.Except(active.paths,Names)).OrderBy(x=>x,Names).ToArray();
                var newKeys = (undo ? incoming.keys.Intersect(active.keys,StringComparer.Ordinal)
                                    : incoming.keys.Except(active.keys,Names)).OrderBy(x=>x,Names).ToArray();
                int added = newPaths.Length + newKeys.Length;
                if (!undo && active.paths.Count + active.keys.Count + added > MaximumRules)
                    throw new IOException("合并后最多保存 " + MaximumRules + " 条排除规则。");
                if(!undo)foreach (string path in newPaths)
                    RequireUnlinkedPath(path, "请为链接选择实际文件或目录：");
                string revision;
                using (var hash = SHA256.Create()) {
                    string snapshot = (undo?"undo\n":"") + Json.Serialize(active.Pack()) + "\n" + Json.Serialize(incoming.Pack()) + "\n" + count;
                    revision = Convert.ToBase64String(hash.ComputeHash(Encoding.UTF8.GetBytes(snapshot)));
                }
                if (!apply) return new {revision, paths=newPaths, keys=newKeys, skipped=count-added};
                if (!String.Equals(expectedRevision, revision, StringComparison.Ordinal))
                    throw new IOException("配置或本机排除规则已变化，请重新导入并核对预览。");
                if (selection!=null) {
                    int selected;
                    var picked=ParseTransfer(selection,out selected);
                    if(selected==0||selected!=picked.paths.Count+picked.keys.Count||
                       picked.paths.Except(newPaths,StringComparer.Ordinal).Any()||
                       picked.keys.Except(newKeys,StringComparer.Ordinal).Any())
                        throw new IOException("所选排除规则不在本次预览中。");
                    newPaths=picked.paths.ToArray();
                    newKeys=picked.keys.ToArray();
                    added=selected;
                }
                if (undo) {
                    if (selection==null)throw new IOException("请先选择要撤回的排除规则。");
                    active.paths.ExceptWith(newPaths);
                    active.keys.ExceptWith(newKeys);
                    active.Save();
                    return new {rules=active.Pack(),removed=added};
                }
                if (added > 0) {
                    active.paths.UnionWith(newPaths);
                    active.keys.UnionWith(newKeys);
                    active.Save();
                }
                return new {rules=active.Pack(), added};
            });
        }

        void Save()
        {
            string file = StoragePath;
            string folder = Path.GetDirectoryName(file);
            Directory.CreateDirectory(folder);
            if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("排除规则目录经过重解析点。");
            WriteDocument(file, Pack());
        }

        static void WriteDocument(string file, object document)
        {
            byte[] content = Encoding.UTF8.GetBytes(Json.Serialize(document));
            if (content.Length > Json.MaxJsonLength) throw new IOException("排除规则文件过大。");
            string temporary = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try {
                DesktopAccount.Require();
                File.WriteAllBytes(temporary, content);
                if (File.Exists(file)) File.Replace(temporary, file, null);
                else File.Move(temporary, file);
            } finally { if (File.Exists(temporary)) File.Delete(temporary); }
        }
    }
}
