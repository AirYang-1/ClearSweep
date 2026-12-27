using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

namespace ClearSweep
{
    // Only the Explorer verbs can create user keys. Machine changes have
    // a separate operation restricted to a verified, childless uninstall key.
    internal sealed class RegistryTransaction : IDisposable
    {
        const string Error="无法核对注册表事务。请刷新检查登记状态。";
        const string Changed="登记在确认后发生变化。请重新核对。";
        static readonly IntPtr User=new IntPtr(unchecked((int)0x80000001));
        const int Read=0x20019|0x100;
        const int Set=0x0002;

        [DllImport("ktmw32.dll",SetLastError=true,CharSet=CharSet.Unicode)]
        static extern IntPtr CreateTransaction(IntPtr attributes,IntPtr id,uint options,uint level,uint flags,uint timeout,string name);
        [DllImport("ktmw32.dll",SetLastError=true)] static extern bool CommitTransaction(IntPtr tx);
        [DllImport("ktmw32.dll",SetLastError=true)] static extern bool RollbackTransaction(IntPtr tx);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)]
        static extern int RegOpenKeyTransactedW(IntPtr hive,string path,int options,int access,out SafeRegistryHandle key,IntPtr tx,IntPtr reserved);
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)]
        static extern int RegCreateKeyTransactedW(IntPtr hive,string path,int reserved,string cls,int options,int access,
            IntPtr security,out SafeRegistryHandle key,out int disposition,IntPtr tx,IntPtr extended);
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)]
        static extern int RegDeleteKeyTransactedW(IntPtr hive,string path,int view,int reserved,IntPtr tx,IntPtr extended);
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)]
        static extern int RegQueryValueExW(SafeRegistryHandle key,string name,IntPtr reserved,out int type,byte[] value,ref int length);
        internal IntPtr Handle;
        bool committed;
        static readonly Encoding StrictText=new UnicodeEncoding(false,false,true);
        // Keep the original value type and require a bounded, terminated string.
        internal static string ReadString(RegistryKey key,string name,out string type) {
            type="";
            var buffer=new byte[8194];int n=buffer.Length,t;
            int code=RegQueryValueExW(key.Handle,name,IntPtr.Zero,out t,buffer,ref n);
            if(code==2)return "";
            type="Invalid";
            if(code!=0&&code!=234)throw new IOException(Error);
            if(code!=0||(t!=1&&t!=2)||n<2||n%2!=0||buffer[n-1]!=0||buffer[n-2]!=0)return "";
            string raw;
            try {raw=StrictText.GetString(buffer,0,n-2);}
            catch(DecoderFallbackException) {return "";}
            if(raw.Any(Char.IsControl))return "";
            type=t==1?"String":"ExpandString";
            return raw;
        }
        internal RegistryTransaction() {
            Handle=CreateTransaction(IntPtr.Zero,IntPtr.Zero,0,0,0,10000,"ClearSweep");
            if(Handle==new IntPtr(-1)||Handle==IntPtr.Zero)throw new IOException(Error);
        }
        internal void Commit() {
            if(!CommitTransaction(Handle))throw new IOException(Changed);
            committed=true;
        }
        public void Dispose() {
            if(!committed)RollbackTransaction(Handle);
            CloseHandle(Handle);
        }
        internal RegistryKey Open(IntPtr hive,string path,string sid=null,RegistryView view=RegistryView.Registry64) {
            SafeRegistryHandle h;
            int code=RegOpenKeyTransactedW(hive,path,8,0x20019|(int)view,out h,Handle,IntPtr.Zero); // REG_OPTION_OPEN_LINK
            if(code==2||code==3)return null;
            if(code!=0)throw new IOException(Error);
            var key=RegistryKey.FromHandle(h,view);
            try {
                if(key.GetValueNames().Contains("SymbolicLinkValue",StringComparer.OrdinalIgnoreCase)) {
                    // HKCU\Software\Classes itself normally links to the logged-on
                    // user's Classes hive. No descendant or other destination qualifies.
                    if(hive!=User||path!=@"Software\Classes"||String.IsNullOrEmpty(sid))throw new IOException(Error);
                    var link=new byte[512];int length=link.Length,type;
                    if(RegQueryValueExW(h,"SymbolicLinkValue",IntPtr.Zero,out type,link,ref length)!=0||type!=6||
                       !String.Equals(Encoding.Unicode.GetString(link,0,length).TrimEnd('\0'),
                            @"\Registry\User\"+sid+"_Classes",StringComparison.OrdinalIgnoreCase))throw new IOException(Error);
                }
                return key;
            }catch{key.Dispose();throw;}
        }
        internal RegistryKey Create(string path) {
            SafeRegistryHandle h;int disposition;
            int code=RegCreateKeyTransactedW(User,path,0,null,0,Read|Set,IntPtr.Zero,out h,out disposition,Handle,IntPtr.Zero);
            if(code!=0)throw new IOException(Error);
            if(disposition!=1){h.Dispose();throw new IOException(Changed);}
            return RegistryKey.FromHandle(h,RegistryView.Registry64);
        }
        internal void Delete(string path) {
            // No recursive deletes. Extra values and children invalidate ownership.
            if(RegDeleteKeyTransactedW(User,path,0x100,0,Handle,IntPtr.Zero)!=0)throw new IOException(Changed);
        }
        internal bool RemoveMachineLeaf(AppEntry app) {
            if(app.Hive!=RegistryHive.LocalMachine||!Cleanup.IsOrphan(app))return false;
            return RemoveLeaf(new IntPtr(unchecked((int)0x80000002)),app);
        }
#if INVENTORY_FIXTURE
        internal bool VerifyLeaf(AppEntry app) {
            if(!System.Text.RegularExpressions.Regex.IsMatch(app.Key,@"^Software\\ClearSweepPrivilegeTest-[0-9a-f]{32}$"))
                throw new IOException();
            return RemoveLeaf(User,app);
        }
#endif
        bool RemoveLeaf(IntPtr hive,AppEntry app) {
            using(var key=Open(hive,app.Key,null,app.View)) {
                if(key==null||key.SubKeyCount!=0||!Cleanup.MatchesRegistration(key,app)||
                   !Cleanup.MatchesDisplayIdentity(key,app)||Inventory.RegistrationStamp(key).ToString(
                        System.Globalization.CultureInfo.InvariantCulture)!=app.RegistryRevision)return false;
            }
            DesktopAccount.Require();
            return RegDeleteKeyTransactedW(hive,app.Key,(int)app.View,0,Handle,IntPtr.Zero)==0;
        }
    }
}
