using System;
using System.IO;
using System.Windows.Forms;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Reflection;
[assembly:AssemblyTitle("ORION Desktop")]
[assembly:AssemblyVersion("1.0.0.0")]
class Launcher {
 [DllImport("user32.dll",CharSet=CharSet.Unicode)]static extern IntPtr FindWindow(string cls,string title);
 [DllImport("user32.dll")]static extern bool ShowWindow(IntPtr h,int cmd);
 [DllImport("user32.dll")]static extern bool SetForegroundWindow(IntPtr h);
 [STAThread]static void Main(){
    var h=FindWindow(null,"ORION Desktop");
    if(h!=IntPtr.Zero){ShowWindow(h,9);SetForegroundWindow(h);return;}
    var dir=AppDomain.CurrentDomain.BaseDirectory;
    var python=Path.GetFullPath(Path.Combine(dir,@"..\.venv\Scripts\pythonw.exe"));
    var app=Path.Combine(dir,"desktop.py");
    try{
      if(!File.Exists(python)||!File.Exists(app))throw new FileNotFoundException("Keep the local Buddy installation and ORION-Mobile folder in place.");
      Process.Start(new ProcessStartInfo(python,"-E -B \""+app+"\""){WorkingDirectory=dir,UseShellExecute=false});
    }catch(Exception e){MessageBox.Show(e.Message,"ORION Desktop");}
 }
}
