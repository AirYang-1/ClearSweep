using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Threading;

namespace ClearSweep
{
    // Windows 10/11 Shell recycling. Never fall back to permanent deletion.
    internal static class ShellRecycle
    {
        [DllImport("shell32.dll", CharSet=CharSet.Unicode, PreserveSig=true)]
        static extern int SHCreateItemFromParsingName(string path,IntPtr context,ref Guid iid,out IShellItem item);
        static void Check(int hr) { if(hr<0)Marshal.ThrowExceptionForHR(hr); }

        internal static string RecoveryStatus(string receipt)
        {
            // Older Shell receipts may lack a local filesystem path. Only inspect the exact
            // Windows recycling entry for this account and drive. Never enumerate user files.
            if (!Util.LocalPath(receipt) || receipt.IndexOf(':', 2) >= 0 ||
                !String.Equals(receipt, Path.GetFullPath(receipt), StringComparison.OrdinalIgnoreCase)) return "unknown";
            string root = Path.GetPathRoot(receipt);
            string bin = Path.Combine(root, "$Recycle.Bin");
            string account;
            using (var identity = WindowsIdentity.GetCurrent()) account = Path.Combine(bin, identity.User.Value);
            string leaf = Path.GetFileName(receipt);
            if (!String.Equals(Path.GetDirectoryName(receipt), account, StringComparison.OrdinalIgnoreCase) ||
                !leaf.StartsWith("$R", StringComparison.OrdinalIgnoreCase) || leaf.Length <= 2) return "unknown";

            var drive = new DriveInfo(root);
            if (drive.DriveType == DriveType.NoRootDirectory) return "offline";
            if (drive.DriveType != DriveType.Fixed && drive.DriveType != DriveType.Removable) return "unknown";
            if (!drive.IsReady) return "offline";
            foreach (var parent in new[] {bin, account}) {
                var attrs = Util.AttributesOrMissing(parent);
                if (!attrs.HasValue) return drive.IsReady ? "missing" : "offline";
                if ((attrs.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
                    return "unknown";
            }

            var item = Util.AttributesOrMissing(receipt);
            if (!drive.IsReady) return "offline";
            // Windows can leave the $I metadata behind after an item is restored.
            if (!item.HasValue) return "missing";
            var info = Util.AttributesOrMissing(Path.Combine(account, "$I" + leaf.Substring(2)));
            if (!info.HasValue) return drive.IsReady ? "incomplete" : "offline";
            if ((item.Value & FileAttributes.ReparsePoint) != 0 ||
                (info.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0) return "unknown";
            return "present";
        }

        internal static string Move(string path)
        {
            return MoveChecked(path,null);
        }

        internal static string MoveChecked(string path, Action verify)
        {
            return ScanExclusions.ProtectPath(path, () => MoveToRecycleBin(path,verify));
        }

        static string MoveToRecycleBin(string path, Action verify)
        {
            if (!Cleanup.AllowedPath(path)) throw new IOException("路径变化或受到系统保护，请重新扫描。");
            if(Thread.CurrentThread.GetApartmentState()!=ApartmentState.STA)
                throw new InvalidOperationException("回收站操作需要 STA 线程。");
            IFileOperation operation=null;IShellItem item=null;
            try {
                operation=(IFileOperation)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("3AD05575-8857-4850-9277-11B85BDB8E09")));
                // Recycle only; report errors to ClearSweep and stop at the first failure.
                const uint flags=0x00080000|0x00100000|0x20000000|0x0040|0x0010|0x0004|0x0400;
                Check(operation.SetOperationFlags(flags));
                var iid=typeof(IShellItem).GUID;
                Check(SHCreateItemFromParsingName(Path.GetFullPath(path),IntPtr.Zero,ref iid,out item));
                var sink=new RecycleSink {BeforeRecycle=() => {
                    if (verify!=null) verify();
                    if (!CleanupPaths.Current().Allows(path,false))
                        throw new IOException("目录保护范围已变化，请重新扫描。");
                    DesktopAccount.Require();
                }};
                Check(operation.DeleteItem(item,sink));
                int hr=operation.PerformOperations();
                if(sink.ValidationError!=null)throw new IOException(sink.ValidationError.Message,sink.ValidationError);
                bool aborted;Check(operation.GetAnyOperationsAborted(out aborted));
                if(hr<0||sink.ItemResult<0)throw new COMException("回收站返回结果：操作 0x"+hr.ToString("X8")+"，项目 0x"+sink.ItemResult.ToString("X8")+"，标志 0x"+sink.LastFlags.ToString("X8"),hr<0?hr:sink.ItemResult);
                if(aborted||!sink.Recycled)throw new IOException("Windows 未确认项目已进入回收站。操作已停止。",unchecked((int)0x80004004));
                if(Directory.Exists(path)||File.Exists(path))throw new IOException("原路径仍然存在，请刷新后重新审阅。");
                return sink.RecycledPath;
            } catch(COMException e) {
                throw new IOException("Windows 回收站操作失败（0x"+e.ErrorCode.ToString("X8")+"）："+e.Message+"\n请检查文件占用、访问权限以及所在磁盘的回收站状态。",e);
            } finally {
                if(item!=null)Marshal.ReleaseComObject(item);
                if(operation!=null)Marshal.ReleaseComObject(operation);
            }
        }
    }

    [ComImport,Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IShellItem
    {
        [PreserveSig]int BindToHandler(IntPtr context,ref Guid handler,ref Guid iid,out IntPtr result);
        [PreserveSig]int GetParent(out IShellItem parent);
        [PreserveSig]int GetDisplayName(uint kind,out IntPtr name);
        [PreserveSig]int GetAttributes(uint mask,out uint attributes);
        [PreserveSig]int Compare(IShellItem other,uint hint,out int order);
    }
    [ComImport,Guid("947AAB5F-0A5C-4C13-B4D6-4BF7836FC9F8"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IFileOperation
    {
        [PreserveSig]int Advise(IFileOperationProgressSink sink,out uint cookie);
        [PreserveSig]int Unadvise(uint cookie);
        [PreserveSig]int SetOperationFlags(uint flags);
        [PreserveSig]int SetProgressMessage([MarshalAs(UnmanagedType.LPWStr)]string message);
        [PreserveSig]int SetProgressDialog(IntPtr dialog);
        [PreserveSig]int SetProperties(IntPtr properties);
        [PreserveSig]int SetOwnerWindow(IntPtr window);
        [PreserveSig]int ApplyPropertiesToItem(IShellItem item);
        [PreserveSig]int ApplyPropertiesToItems(IntPtr items);
        [PreserveSig]int RenameItem(IShellItem item,[MarshalAs(UnmanagedType.LPWStr)]string name,IntPtr sink);
        [PreserveSig]int RenameItems(IntPtr items,[MarshalAs(UnmanagedType.LPWStr)]string name);
        [PreserveSig]int MoveItem(IShellItem item,IShellItem destination,[MarshalAs(UnmanagedType.LPWStr)]string name,IntPtr sink);
        [PreserveSig]int MoveItems(IntPtr items,IShellItem destination);
        [PreserveSig]int CopyItem(IShellItem item,IShellItem destination,[MarshalAs(UnmanagedType.LPWStr)]string name,IntPtr sink);
        [PreserveSig]int CopyItems(IntPtr items,IShellItem destination);
        [PreserveSig]int DeleteItem(IShellItem item,IFileOperationProgressSink sink);
        [PreserveSig]int DeleteItems(IntPtr items);
        [PreserveSig]int NewItem(IShellItem destination,uint attributes,[MarshalAs(UnmanagedType.LPWStr)]string name,[MarshalAs(UnmanagedType.LPWStr)]string template,IntPtr sink);
        [PreserveSig]int PerformOperations();
        [PreserveSig]int GetAnyOperationsAborted([MarshalAs(UnmanagedType.Bool)]out bool aborted);
    }
    [ComVisible(true),Guid("04B0F1A7-9490-44BC-96E1-4296A31252E2"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IFileOperationProgressSink
    {
        [PreserveSig]int StartOperations();
        [PreserveSig]int FinishOperations(int result);
        [PreserveSig]int PreRenameItem(uint flags,IShellItem item,[MarshalAs(UnmanagedType.LPWStr)]string name);
        [PreserveSig]int PostRenameItem(uint flags,IShellItem item,[MarshalAs(UnmanagedType.LPWStr)]string name,int result,IShellItem created);
        [PreserveSig]int PreMoveItem(uint flags,IShellItem item,IShellItem destination,[MarshalAs(UnmanagedType.LPWStr)]string name);
        [PreserveSig]int PostMoveItem(uint flags,IShellItem item,IShellItem destination,[MarshalAs(UnmanagedType.LPWStr)]string name,int result,IShellItem created);
        [PreserveSig]int PreCopyItem(uint flags,IShellItem item,IShellItem destination,[MarshalAs(UnmanagedType.LPWStr)]string name);
        [PreserveSig]int PostCopyItem(uint flags,IShellItem item,IShellItem destination,[MarshalAs(UnmanagedType.LPWStr)]string name,int result,IShellItem created);
        [PreserveSig]int PreDeleteItem(uint flags,IShellItem item);
        [PreserveSig]int PostDeleteItem(uint flags,IShellItem item,int result,IShellItem created);
        [PreserveSig]int PreNewItem(uint flags,IShellItem destination,[MarshalAs(UnmanagedType.LPWStr)]string name);
        [PreserveSig]int PostNewItem(uint flags,IShellItem destination,[MarshalAs(UnmanagedType.LPWStr)]string name,[MarshalAs(UnmanagedType.LPWStr)]string template,uint attributes,int result,IShellItem created);
        [PreserveSig]int UpdateProgress(uint total,uint complete);
        [PreserveSig]int ResetTimer();
        [PreserveSig]int PauseTimer();
        [PreserveSig]int ResumeTimer();
    }
    [ComVisible(true),ClassInterface(ClassInterfaceType.None)]
    public sealed class RecycleSink:IFileOperationProgressSink
    {
        public int ItemResult=unchecked((int)0x80004004);
        public bool Recycled;
        public string RecycledPath="";
        public uint LastFlags;
        internal Action BeforeRecycle;
        internal Exception ValidationError;
        public int PreDeleteItem(uint flags,IShellItem item)
        {
            LastFlags=flags;
            if ((flags&0x80)==0) return unchecked((int)0x80004004);
            try { if(BeforeRecycle!=null) BeforeRecycle(); }
            catch(Exception error) { ValidationError=error; return unchecked((int)0x80004004); }
            return 0;
        }
        public int PostDeleteItem(uint flags,IShellItem item,int result,IShellItem created)
        {
            ItemResult=result;Recycled=result>=0&&created!=null;
            if(Recycled) {
                IntPtr text;
                if(created.GetDisplayName(0x80058000,out text)>=0&&text!=IntPtr.Zero) {
                    try {RecycledPath=Marshal.PtrToStringUni(text);}finally{Marshal.FreeCoTaskMem(text);}
                }
            }
            return Recycled?0:unchecked((int)0x80004004);
        }
        public int StartOperations(){return 0;}
        public int FinishOperations(int result){return 0;}
        public int PreRenameItem(uint f,IShellItem i,string n){return 0;}
        public int PostRenameItem(uint f,IShellItem i,string n,int r,IShellItem c){return 0;}
        public int PreMoveItem(uint f,IShellItem i,IShellItem d,string n){return 0;}
        public int PostMoveItem(uint f,IShellItem i,IShellItem d,string n,int r,IShellItem c){return 0;}
        public int PreCopyItem(uint f,IShellItem i,IShellItem d,string n){return 0;}
        public int PostCopyItem(uint f,IShellItem i,IShellItem d,string n,int r,IShellItem c){return 0;}
        public int PreNewItem(uint f,IShellItem d,string n){return 0;}
        public int PostNewItem(uint f,IShellItem d,string n,string t,uint a,int r,IShellItem c){return 0;}
        public int UpdateProgress(uint t,uint c){return 0;}
        public int ResetTimer(){return 0;}
        public int PauseTimer(){return 0;}
        public int ResumeTimer(){return 0;}
    }
}
