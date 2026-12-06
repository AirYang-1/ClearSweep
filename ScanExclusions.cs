using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;

namespace ClearSweep
{
    internal sealed class ScanExclusions
    {
        const int MaximumRules = 256;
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

        ScanExclusions(IEnumerable<string> paths, IEnumerable<string> keys)
        {
            this.paths = new HashSet<string>(paths.Select(NormalizePath), Names);
            this.keys = new HashSet<string>(keys.Select(NormalizeKey), Names);
            if (this.paths.Count + this.keys.Count > MaximumRules)
                throw new IOException("排除规则最多保存 " + MaximumRules + " 项。");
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

        internal static string NormalizeKey(string input)
        {
            string value = (input ?? "").Trim();
            value = Regex.Replace(value, @"\s+\[Registry(?:32|64)\]$", "", RegexOptions.IgnoreCase);
            int separator = value.IndexOf('\\');
            if (separator < 0) throw new ArgumentException("请输入 HKCU 或 HKLM 开头的完整登记路径。");
            string hive = value.Substring(0, separator).ToUpperInvariant();
            if (hive == "HKCU") hive = "HKEY_CURRENT_USER";
            if (hive == "HKLM") hive = "HKEY_LOCAL_MACHINE";
            string key = value.Substring(separator + 1).TrimEnd('\\');
            if ((hive != "HKEY_CURRENT_USER" && hive != "HKEY_LOCAL_MACHINE") ||
                key.Split('\\').Any(String.IsNullOrEmpty) || key.Any(Char.IsControl) ||
                key.IndexOfAny(new[]{'*', '?', '/', '"'}) >= 0)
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
            return keys.Count != 0 && Overlaps(keys, NormalizeKey(key));
        }

        internal bool SkipsSearchPath(string path)
        {
            return paths.Any(rule => Util.Under(path,rule));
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
            if (add && kind=="path") {
                for (string current = rule; current != null; current = Path.GetDirectoryName(current)) {
                    var attributes=Util.AttributesOrMissing(current);
                    if (attributes.HasValue && (attributes.Value & FileAttributes.ReparsePoint)!=0)
                        throw new IOException("请为链接选择实际文件或目录。");
                }
            }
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

        void Save()
        {
            string file = StoragePath;
            string folder = Path.GetDirectoryName(file);
            Directory.CreateDirectory(folder);
            if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("排除规则目录经过重解析点。");
            string temporary = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try {
                File.WriteAllText(temporary, Json.Serialize(Pack()), new UTF8Encoding(false));
                if (File.Exists(file)) File.Replace(temporary, file, null);
                else File.Move(temporary, file);
            } finally { if (File.Exists(temporary)) File.Delete(temporary); }
        }
    }
}
