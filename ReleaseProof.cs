using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Cryptography.Pkcs;
using System.Security.Cryptography.X509Certificates;

namespace ClearSweep
{
    internal static class ReleaseProof
    {
        // Only reviewed public certificate SHA-256 fingerprints belong here.
        // No release key has been designated yet. Never accept pins from the
        // network, a local settings file, the selected EXE or the caller.
        static readonly string[] ReleaseSigners=new string[0];

        internal sealed class Evidence
        {
            public string digest="",windows="unknown",publisher="",publisherId="";
            public string signature="none",signerId="";
        }

        static string Hex(byte[] value)
        {
            return BitConverter.ToString(value).Replace("-","").ToLowerInvariant();
        }

        static string Fingerprint(X509Certificate2 cert)
        {
            using(var hash=SHA256.Create())return Hex(hash.ComputeHash(cert.RawData));
        }

        [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
        struct TrustFile
        {
            public uint Size;
            [MarshalAs(UnmanagedType.LPWStr)] public string Path;
            public IntPtr Handle, Subject;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct TrustData
        {
            public uint Size;
            public IntPtr Policy, Client;
            public uint UI, Revocation, Choice;
            public IntPtr File;
            public uint StateAction;
            public IntPtr State, Url;
            public uint Flags, Context;
            public IntPtr SignatureSettings;
        }

        [DllImport("wintrust.dll", ExactSpelling=true)]
        static extern int WinVerifyTrust(IntPtr window, [In] ref Guid action, [In,Out] ref TrustData data);

        [StructLayout(LayoutKind.Sequential)]
        struct ProviderCertHeader
        {
            public uint Size;
            public IntPtr Certificate;
        }

        [DllImport("wintrust.dll", ExactSpelling=true)]
        static extern IntPtr WTHelperProvDataFromStateData(IntPtr state);
        [DllImport("wintrust.dll", ExactSpelling=true)]
        static extern IntPtr WTHelperGetProvSignerFromChain(IntPtr data,uint index,bool counter,uint counterIndex);
        [DllImport("wintrust.dll", ExactSpelling=true)]
        static extern IntPtr WTHelperGetProvCertFromChain(IntPtr signer,uint index);

        static void Publisher(IntPtr state,Evidence output)
        {
            // Only the signer actually checked by WinVerifyTrust, not a name
            // copied from VERSIONINFO or from another embedded certificate.
            if(state==IntPtr.Zero)return;
            IntPtr provider=WTHelperProvDataFromStateData(state);
            if(provider==IntPtr.Zero)return;
            IntPtr signer=WTHelperGetProvSignerFromChain(provider,0,false,0);
            if(signer==IntPtr.Zero)return;
            IntPtr pointer=WTHelperGetProvCertFromChain(signer,0);
            if(pointer==IntPtr.Zero||Marshal.ReadInt32(pointer)<Marshal.SizeOf(typeof(ProviderCertHeader)))return;
            var item=(ProviderCertHeader)Marshal.PtrToStructure(pointer,typeof(ProviderCertHeader));
            if(item.Certificate==IntPtr.Zero)return;
            using(var cert=new X509Certificate2(item.Certificate)) {
                output.publisherId=Fingerprint(cert);
                string name=cert.GetNameInfo(X509NameType.SimpleName,false);
                output.publisher=new string(name.Where(c=>!Char.IsControl(c)).Take(256).ToArray());
            }
        }

        internal static string Windows(string path,IntPtr handle,Evidence output)
        {
            var file=new TrustFile {Size=(uint)Marshal.SizeOf(typeof(TrustFile)),Path=path,Handle=handle};
            IntPtr pointer=Marshal.AllocHGlobal((int)file.Size);
            Marshal.StructureToPtr(file,pointer,false);
            var action=new Guid("00AAC56B-CD44-11D0-8CC2-00C04FC295EE");
            // WTD_UI_NONE, WTD_CHOICE_FILE, WTD_CACHE_ONLY_URL_RETRIEVAL.
            var data=new TrustData {Size=(uint)Marshal.SizeOf(typeof(TrustData)),UI=2,Choice=1,File=pointer,
                                    Flags=0x1000,StateAction=1};
            try {
                int status=WinVerifyTrust(new IntPtr(-1),ref action,ref data);
                if(status==0) {
                    if(output!=null) {
                        try {Publisher(data.State,output);}
                        catch(EntryPointNotFoundException) {}
                        catch(CryptographicException) {}
                    }
                    return "trusted";
                }
                if(status==unchecked((int)0x800B0100))return "absent";
                if(status==unchecked((int)0x80096010))return "mismatch";
                return "untrusted";
            } finally {
                try {
                    if(data.State!=IntPtr.Zero) {
                        data.StateAction=2;
                        WinVerifyTrust(new IntPtr(-1),ref action,ref data);
                    }
                } finally {Marshal.DestroyStructure(pointer,typeof(TrustFile));Marshal.FreeHGlobal(pointer);}
            }
        }

        // Detached CMS over the exact manifest bytes. Windows publisher trust
        // and the release certificate are independent authorities.
        internal static string CheckManifest(byte[] content,byte[] signature,string[] pins,Evidence result)
        {
            if(content.Length==0||content.Length>4096||signature.Length==0||signature.Length>131072)return "invalid";
            try {
                var embedded=new SignedCms();
                embedded.Decode(signature);
                if(embedded.ContentInfo.Content.Length!=0)return "invalid";
                var cms=new SignedCms(new ContentInfo(content),true);
                cms.Decode(signature);
                if(cms.SignerInfos.Count!=1)return "invalid";
                var signer=cms.SignerInfos[0];
                if(!new[]{"2.16.840.1.101.3.4.2.1","2.16.840.1.101.3.4.2.2","2.16.840.1.101.3.4.2.3"}
                    .Contains(signer.DigestAlgorithm.Value))return "invalid";
                var certificate=signer.Certificate;
                if(certificate==null)return "invalid";
                cms.CheckSignature(true);
                result.signerId=Fingerprint(certificate);
                if(!pins.Contains(result.signerId,StringComparer.OrdinalIgnoreCase))return "unrecognized";
                return "verified";
            } catch(CryptographicException){return "invalid";}
            catch(ArgumentException){return "invalid";}
            catch(InvalidOperationException){return "invalid";}
        }

        internal static Evidence Inspect(string filename,string manifest,string signature)
        {
            string path=Rescue.RequireExecutable(filename);
            var output=new Evidence();
            using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                using(var hash=SHA256.Create())output.digest=Hex(hash.ComputeHash(stream));
                stream.Position=0;
                output.windows=Windows(path,stream.SafeFileHandle.DangerousGetHandle(),output);
                GC.KeepAlive(stream);
            }
            if(signature.Length>0) {
                if(manifest.Length>5464||signature.Length>174764)throw new IOException("发布签名超出大小限制。");
                output.signature=CheckManifest(Convert.FromBase64String(manifest),Convert.FromBase64String(signature),
                    ReleaseSigners,output);
            }
            return output;
        }
    }
}
