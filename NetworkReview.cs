using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text.RegularExpressions;

namespace ClearSweep
{
    // Adapter inventory is strictly local. A separate, explicitly requested check
    // resolves one absolute host and may send one ICMP echo to a public address.
    internal static class NetworkReview
    {
        internal const string Read="network-adapters",Check="network-check";
        internal static bool Handles(string action) { return action==Read||action==Check; }
        internal sealed class Adapter
        {
            public string label="",type="other",state="unknown";
            public long? speed;
            public bool? dhcp;
            public bool partial=false;
            public string[] addresses={},gateways={},dns={};
        }
        internal sealed class Overview
        {
            public bool partial=false;
            public List<Adapter> items=new List<Adapter>();
        }
        internal sealed class Answer
        {
            public string host,lookup="failed",echo="off",address="";
            public bool requested,limited;
            public long lookupMs;
            public long? echoMs;
            public string[] answers={};
        }

        static string Category(NetworkInterfaceType type) {
            switch(type) {
                case NetworkInterfaceType.Wireless80211:return "wifi";
                case NetworkInterfaceType.Ethernet:case NetworkInterfaceType.GigabitEthernet:
                case NetworkInterfaceType.FastEthernetFx:case NetworkInterfaceType.FastEthernetT:
                case NetworkInterfaceType.Ethernet3Megabit:return "ethernet";
                case NetworkInterfaceType.Ppp:return "ppp";
                case NetworkInterfaceType.Tunnel:return "tunnel";
                case NetworkInterfaceType.Loopback:return "loopback";
                default:return "other";
            }
        }
        static string State(OperationalStatus status) {
            switch(status) {
                case OperationalStatus.Up:return "up";
                case OperationalStatus.Down:return "down";
                case OperationalStatus.Dormant:return "dormant";
                case OperationalStatus.NotPresent:return "missing";
                case OperationalStatus.LowerLayerDown:return "lower";
                default:return "unknown";
            }
        }
        static string Label(string value) {
            return new string((value??"").Where(c=>!Char.IsControl(c)&&
                Char.GetUnicodeCategory(c)!=System.Globalization.UnicodeCategory.Format).Take(256).ToArray()).Trim();
        }
        static bool IP(IPAddress address) {
            return address!=null&&(address.AddressFamily==AddressFamily.InterNetwork||
                                    address.AddressFamily==AddressFamily.InterNetworkV6);
        }
        static string[] Pack(IterableSource source,Adapter item) {
            try {
                var result=source().Where(IP).Select(a=>a.ToString()).Distinct().Take(33).ToArray();
                if(result.Length>32)item.partial=true;
                return result.Take(32).ToArray();
            } catch (Exception ex) {
                if(!Unavailable(ex))throw;
                item.partial=true;return new string[0];
            }
        }
        delegate IEnumerable<IPAddress> IterableSource();
        static bool Unavailable(Exception e) {
            return e is NetworkInformationException||e is NotSupportedException||e is InvalidOperationException||
                e is SocketException||e is UnauthorizedAccessException||e is System.Security.SecurityException;
        }
        internal static Overview Snapshot() {
            var result=new Overview();
            foreach(var adapter in NetworkInterface.GetAllNetworkInterfaces()) {
                if(result.items.Count==256){result.partial=true;break;}
                var row=new Adapter();
                try {
                    row.label=Label(adapter.Name);
                    row.type=Category(adapter.NetworkInterfaceType);
                    row.state=State(adapter.OperationalStatus);
                    try {
                        long speed=adapter.Speed;
                        if(speed>0&&speed<=1000000000000000L)row.speed=speed;
                    } catch(Exception ex){if(!Unavailable(ex))throw;}
                    var properties=adapter.GetIPProperties();
                    row.addresses=Pack(()=>properties.UnicastAddresses.Select(a=>a.Address),row);
                    row.gateways=Pack(()=>properties.GatewayAddresses.Select(a=>a.Address),row);
                    row.dns=Pack(()=>properties.DnsAddresses.Cast<IPAddress>(),row);
                    try {
                        if(adapter.Supports(NetworkInterfaceComponent.IPv4))
                            row.dhcp=properties.GetIPv4Properties().IsDhcpEnabled;
                    } catch(Exception ex){if(!Unavailable(ex))throw;row.partial=true;}
                } catch(Exception ex){if(!Unavailable(ex))throw;row.partial=true;}
                result.items.Add(row);
                if(row.partial)result.partial=true;
            }
            return result;
        }
        internal static bool ValidHost(string name) {
            if(String.IsNullOrEmpty(name)||name.Length>253||!name.Contains("."))return false;
            IPAddress parsed;
            if(IPAddress.TryParse(name,out parsed))return false;
            string[] labels=name.Split('.');
            string top=labels.Last();
            return labels.All(part=>Regex.IsMatch(part,@"\A[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\z"))&&
                Regex.IsMatch(top,@"\A(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})\z")&&
                !new[]{"local","localhost","internal","lan","home","arpa","onion","invalid","test"}.Contains(top);
        }
        internal static bool PublicAddress(IPAddress ip) {
            if(!IP(ip)||IPAddress.IsLoopback(ip))return false;
            byte[] b=ip.GetAddressBytes();
            if(b.Length==4) {
                if(b[0]==0||b[0]==10||b[0]==127||b[0]>=224)return false;
                if(b[0]==100&&b[1]>=64&&b[1]<=127||b[0]==169&&b[1]==254||b[0]==172&&b[1]>=16&&b[1]<=31)return false;
                if(b[0]==192&&(b[1]==168||b[1]==0||b[1]==88&&b[2]==99))return false;
                if(b[0]==198&&(b[1]==18||b[1]==19||b[1]==51&&b[2]==100))return false;
                return !(b[0]==203&&b[1]==0&&b[2]==113);
            }
            return ip.ScopeId==0&&(b[0]&0xe0)==0x20&&
                !(b[0]==0x20&&(b[1]==2||b[1]==1&&(b[2]<2||b[2]==0x0d&&b[3]==0xb8)))&&
                !(b[0]==0x3f&&b[1]==0xff);
        }

        static IPAddress[] Resolve(string absolute) {
            IAsyncResult lookup=Dns.BeginGetHostAddresses(absolute,null,null);
            if(!lookup.AsyncWaitHandle.WaitOne(5500))throw new TimeoutException();
            return Dns.EndGetHostAddresses(lookup);
        }
        static long Echo(IPAddress address) {
            using(var session=new Ping()) {
                var reply=session.Send(address,1500);
                if(reply.Status==IPStatus.TimedOut)return -1;
                if(reply.Status!=IPStatus.Success||!address.Equals(reply.Address))return -2;
                return reply.RoundtripTime;
            }
        }
        internal static Answer Lookup(string host,bool echo,Func<string,IPAddress[]> resolver,Func<IPAddress,long> send) {
            if(!ValidHost(host))throw new InvalidDataException();
            var result=new Answer{host=host,requested=echo,echo=echo?"skipped":"off"};
            var timer=Stopwatch.StartNew();
            IPAddress[] ips;
            try {
                ips=resolver(host+".").Where(IP).Distinct().ToArray();
                result.lookup=ips.Length>0?"ok":"none";
            } catch(TimeoutException){result.lookup="timeout";return result;}
            catch(SocketException ex){
                if(ex.SocketErrorCode==SocketError.HostNotFound||ex.SocketErrorCode==SocketError.NoData)result.lookup="none";
                if(ex.SocketErrorCode==SocketError.TimedOut)result.lookup="timeout";
                return result;
            } finally {result.lookupMs=timer.ElapsedMilliseconds;}
            result.limited=ips.Length>16;
            result.answers=ips.Take(16).Select(i=>i.ToString()).ToArray();
            if(!echo||result.limited||ips.Length==0||!ips.All(PublicAddress))return result;
            var ip=ips[0];
            result.address=ip.ToString();
            try {
                long time=send(ip);
                if(time>=0){result.echo="ok";result.echoMs=time;}
                else result.echo=time==-1?"timeout":"unavailable";
            } catch(Exception e) {
                if(!(e is PingException)&&!Unavailable(e))throw;
                result.echo="unavailable";
            }
            return result;
        }
        internal static object Execute(string action,string account,string request,string host,bool echo) {
            Guid id;
            if(!Guid.TryParseExact(request,"N",out id)||request!=id.ToString("N")||id==Guid.Empty||
               !Handles(action)||action==Read&&(echo||host!=""))throw new InvalidDataException();
            DesktopAccount.Require(account);
            object value=action==Read?(object)Snapshot():Lookup(host,echo,Resolve,Echo);
            DesktopAccount.Require(account);
            return new {action,account,request,value};
        }
    }
}
