using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Web.Script.Serialization;

namespace ClearSweep
{
    internal static class FileBackups
    {
#if INVENTORY_FIXTURE
        internal static string TestDataRoot;
        static string DataRoot { get { return TestDataRoot ?? Util.DataRoot; } }
#else
        static string DataRoot { get { return Util.DataRoot; } }
#endif
        static string Root { get { return Path.Combine(DataRoot, "FileBackups"); } }
        static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 32768 };

        public sealed class Snapshot
        {
            public string path { get; set; }
            public string digest { get; set; }
            public string account { get; set; }
        }

        static string Account()
        {
            using (var identity = WindowsIdentity.GetCurrent()) return identity.User.Value;
        }

        static string Id(string id)
        {
            Guid parsed;
            if (!Guid.TryParseExact(id, "N", out parsed) || id != parsed.ToString("N"))
                throw new InvalidOperationException("备份编号无效。");
            return id;
        }

        static void RequireDirectory(string path)
        {
            var attributes = Util.AttributesOrMissing(path);
            if (!attributes.HasValue || (attributes.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
                throw new IOException("需要可访问且没有链接的目录：" + path);
        }

        static void CheckAncestors(string path)
        {
            if (!Util.LocalPath(path) || new DriveInfo(Path.GetPathRoot(path)).DriveType != DriveType.Fixed)
                throw new IOException("独立备份需要本机固定磁盘：" + path);
            for (string current = path; current != null; current = Path.GetDirectoryName(current))
                RequireDirectory(current);
        }

        static void EnsureDirectory(string path)
        {
            if (!Util.AttributesOrMissing(path).HasValue) Directory.CreateDirectory(path);
            RequireDirectory(path);
        }

        static string BatchPath(string batch, bool create)
        {
            string result = Path.Combine(Root, Id(batch));
            if (create) {
                CheckAncestors(Path.GetDirectoryName(DataRoot));
                EnsureDirectory(DataRoot);
                EnsureDirectory(Root);
                EnsureDirectory(result);
            }
            CheckAncestors(result);
            return result;
        }

        internal static string ValidateOriginal(string path)
        {
            string full = Util.Full(path);
            if (String.IsNullOrEmpty(full) || full.IndexOf(':', 2) >= 0 || !Cleanup.AllowedPath(full))
                throw new IOException("无法使用受保护或无效的原始路径：" + path);
            return full;
        }

        static string Fingerprint(string source, string destination = null)
        {
            using (var treeHash = SHA256.Create())
            using (var fileHash = SHA256.Create())
            using (var stream = new CryptoStream(Stream.Null, treeHash, CryptoStreamMode.Write))
            using (var writer = new BinaryWriter(stream, Encoding.UTF8)) {
                int count = 0;
                Walk(source, destination, "", writer, fileHash, ref count);
                writer.Flush();
                stream.FlushFinalBlock();
                return BitConverter.ToString(treeHash.Hash).Replace("-", "");
            }
        }

        static void Walk(string source, string destination, string relative, BinaryWriter writer, SHA256 hash, ref int count)
        {
            if (++count > 25001) throw new IOException("备份超过 25000 个目录项目，请分开处理。");
            var attributes = File.GetAttributes(source);
            if ((attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException("备份和恢复会停止于链接或重解析点：" + source);
            bool directory = (attributes & FileAttributes.Directory) != 0;
            writer.Write(relative);
            writer.Write(directory);
            if (directory) {
                if (destination != null) Directory.CreateDirectory(destination);
                foreach (string child in Directory.GetFileSystemEntries(source).OrderBy(p => p, StringComparer.Ordinal)) {
                    string name = Path.GetFileName(child);
                    Walk(child, destination == null ? null : Path.Combine(destination, name),
                         Path.Combine(relative, name), writer, hash, ref count);
                }
                return;
            }
            using (var input = new FileStream(source, FileMode.Open, FileAccess.Read, FileShare.Read)) {
                writer.Write(input.Length);
                writer.Write(hash.ComputeHash(input));
                if (destination != null) File.Copy(source, destination, false);
            }
        }

        static void DiscardStage(string stage)
        {
            // Only this invocation's unpublished staging directory is eligible.
            if (Util.AttributesOrMissing(stage).HasValue) {
                RequireDirectory(stage);
                Directory.Delete(stage, true);
            }
        }

        internal static string Create(string batch, string original)
        {
            string account = DesktopAccount.Require();
            original = ValidateOriginal(original);
            CheckAncestors(original);
            string folder = BatchPath(batch, true);
            if (new DriveInfo(Path.GetPathRoot(folder)).AvailableFreeSpace < Cleanup.Measure(original))
                throw new IOException("备份磁盘可用空间不足：" + folder);
            string id = Guid.NewGuid().ToString("N");
            string stage = Path.Combine(folder, ".pending-" + id);
            Directory.CreateDirectory(stage);
            try {
                string content = Path.Combine(stage, "files");
                string digest = Fingerprint(original, content);
                if (digest != Fingerprint(content)) throw new IOException("备份读回校验失败：" + original);
                var snapshot = new Snapshot { path = original, digest = digest, account = account };
                File.WriteAllText(Path.Combine(stage, "snapshot.json"), Json.Serialize(snapshot), new UTF8Encoding(false));
                DesktopAccount.Require(account);
                Directory.Move(stage, Path.Combine(folder, id));
                return id;
            } catch (Exception error) {
                try { DiscardStage(stage); }
                catch (Exception) { throw new IOException(error.Message + "\n未完成的备份暂存目录：" + stage, error); }
                throw;
            }
        }

        sealed class BackupProblem : IOException
        {
            public readonly string Status;
            public BackupProblem(string status, string message) : base(message) { Status = status; }
        }

        static Snapshot Read(string batch, string id, string expectedPath, out string content)
        {
            if (!Util.AttributesOrMissing(Path.Combine(Root, Id(batch), Id(id))).HasValue)
                throw new DirectoryNotFoundException("该目录的独立备份已不存在。");
            string folder = Path.Combine(BatchPath(batch, false), Id(id));
            RequireDirectory(folder);
            string manifest = Path.Combine(folder, "snapshot.json");
            var attributes = Util.AttributesOrMissing(manifest);
            if (!attributes.HasValue)
                throw new BackupProblem("backup-incomplete", "备份清单已缺失或无法读取：" + folder);
            if ((attributes.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0 || new FileInfo(manifest).Length > 32768)
                throw new BackupProblem("unknown", "备份清单已缺失或无法读取：" + folder);
            var snapshot = Json.Deserialize<Snapshot>(File.ReadAllText(manifest, Encoding.UTF8));
            if (snapshot == null || String.IsNullOrEmpty(snapshot.account) || String.IsNullOrEmpty(snapshot.digest)
                || snapshot.digest.Length != 64 || !String.Equals(snapshot.path, expectedPath, StringComparison.OrdinalIgnoreCase))
                throw new BackupProblem("backup-incomplete", "备份记录与当前账户或所选原路径不匹配。");
            if (snapshot.account != Account())
                throw new BackupProblem("other-account", "备份记录与当前账户或所选原路径不匹配。");
            content = Path.Combine(folder, "files");
            if (!Util.AttributesOrMissing(content).HasValue)
                throw new BackupProblem("backup-incomplete", "备份内容目录已缺失：" + folder);
            RequireDirectory(content);
            return snapshot;
        }

        internal static void VerifyOriginal(string batch, string id, string original)
        {
            original = ValidateOriginal(original);
            CheckAncestors(original);
            string content;
            var snapshot = Read(batch, id, original, out content);
            if (snapshot.digest != Fingerprint(original) || snapshot.digest != Fingerprint(content))
                throw new IOException("备份内容或原目录在清理前发生变化，请重新审阅：" + original);
        }

        internal static string RecoveryStatus(string batch, string id, string original)
        {
            try {
                string content;
                var snapshot = Read(batch, id, Util.Full(original), out content);
                if (snapshot.digest != Fingerprint(content)) return "modified";
            } catch (BackupProblem error) { return error.Status; }
            catch (DirectoryNotFoundException) { return "missing"; }
            catch (UnauthorizedAccessException) { return "restricted"; }
            catch (IOException) { return "unknown"; }
            catch (ArgumentException) { return "unknown"; }
            catch (InvalidOperationException) { return "unknown"; }
            try {
                original = ValidateOriginal(original);
                CheckAncestors(Path.GetDirectoryName(original));
                return Util.AttributesOrMissing(original).HasValue ? "conflict" : "present";
            } catch (IOException) { return "blocked"; }
            catch (UnauthorizedAccessException) { return "blocked"; }
        }

        internal static void Restore(string batch, string id, string original)
        {
            original = ValidateOriginal(original);
            string parent = Path.GetDirectoryName(original);
            CheckAncestors(parent);
            if (Util.AttributesOrMissing(original).HasValue) throw new IOException("原位置已有同名文件或目录，已停止恢复：" + original);
            string content;
            var snapshot = Read(batch, id, original, out content);
            DesktopAccount.Require(snapshot.account);
            if (new DriveInfo(Path.GetPathRoot(parent)).AvailableFreeSpace < Cleanup.Measure(content))
                throw new IOException("原目录所在磁盘可用空间不足：" + parent);
            string stage = Path.Combine(parent, ".clearsweep-restore-" + Guid.NewGuid().ToString("N"));
            try {
                if (snapshot.digest != Fingerprint(content, stage) || snapshot.digest != Fingerprint(stage))
                    throw new IOException("备份内容校验失败，无法恢复：" + original);
                CheckAncestors(parent);
                // Windows directory rename is atomic and fails if the destination appears.
                DesktopAccount.Require(snapshot.account);
                Directory.Move(stage, original);
            } catch (Exception error) {
                try { DiscardStage(stage); }
                catch (Exception) { throw new IOException(error.Message + "\n未完成的恢复暂存目录：" + stage, error); }
                throw;
            }
        }
    }
}
