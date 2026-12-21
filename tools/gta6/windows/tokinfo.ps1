param([int[]]$Pids)
$src=@'
using System;using System.Runtime.InteropServices;
public static class TokI{
[DllImport("kernel32",SetLastError=true)]static extern IntPtr OpenProcess(int a,bool b,int p);
[DllImport("advapi32",SetLastError=true)]static extern bool OpenProcessToken(IntPtr h,int a,out IntPtr t);
[DllImport("advapi32",SetLastError=true)]static extern bool GetTokenInformation(IntPtr t,int c,IntPtr buf,int l,out int r);
[DllImport("advapi32")]static extern IntPtr GetSidSubAuthority(IntPtr sid,int n);
[DllImport("advapi32")]static extern IntPtr GetSidSubAuthorityCount(IntPtr sid);
public static string Info(int pid){IntPtr h=OpenProcess(0x1000,false,pid);if(h==IntPtr.Zero)return "open fail";IntPtr t;if(!OpenProcessToken(h,8,out t))return "tok fail";
IntPtr b=Marshal.AllocHGlobal(256);int r;GetTokenInformation(t,20,b,4,out r);int el=Marshal.ReadInt32(b);
GetTokenInformation(t,25,b,256,out r);IntPtr sid=Marshal.ReadIntPtr(b);int n=Marshal.ReadByte(GetSidSubAuthorityCount(sid));int il=Marshal.ReadInt32(GetSidSubAuthority(sid,n-1));
return "elevated="+el+" integrity=0x"+il.ToString("x");}}
'@
if (-not ('TokI' -as [type])) { Add-Type $src }
foreach ($p in $Pids) { "PID $p " + (Get-Process -Id $p).ProcessName + " " + [TokI]::Info($p) }
