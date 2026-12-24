using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using System.Reflection;
[assembly: AssemblyTitle("下载万物 · Down Everything")]
[assembly: AssemblyVersion("5.2.1.0")]
class Launcher {
    [STAThread]
    static int Main() {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        try {
            string exe = Path.Combine(root, @"runtime\pythonw.exe");
            string script = Path.Combine(root, @"app\desktop.py");
            if (!File.Exists(script) || !File.Exists(exe)) throw new IOException();
            var start = new ProcessStartInfo(exe, "-I -B -X utf8 \"" + script + "\"");
            start.UseShellExecute = false;
            start.WorkingDirectory = Path.Combine(root, "runtime");
            foreach (string name in new [] {"PYTHONHOME","PYTHONPATH","TCL_LIBRARY","TK_LIBRARY","TCLLIBPATH",
                    "NODE_OPTIONS","NODE_PATH","PLAYWRIGHT_NODEJS_PATH","PYTHONSTARTUP","FFREPORT"}) {
                start.EnvironmentVariables.Remove(name);
            }
            start.EnvironmentVariables["PATH"] = start.WorkingDirectory + ";" + Environment.SystemDirectory +
                ";" + Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            using (var process = Process.Start(start)) {
                process.WaitForExit();
                if (process.ExitCode == 0) return 0;
            }
        } catch (Exception) { }
        MessageBox.Show("请完整解压到较短的本机路径，保留所有子目录后再试。\nExtract the whole ZIP to a short local path and try again.",
                        "下载万物 · Down Everything", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return 1;
    }
}
