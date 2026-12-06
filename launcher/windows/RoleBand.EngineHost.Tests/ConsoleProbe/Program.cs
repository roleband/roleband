using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using RoleBand.EngineHost;

internal static class Program
{
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Console.InputEncoding = new UTF8Encoding(false);
        if (args.FirstOrDefault() == "--descendant")
        {
            Thread.Sleep(Timeout.Infinite);
            return 0;
        }
        if (args.FirstOrDefault() == "--cancel-driver") return CancelDriver(args[1], args[2]);
        if (args.FirstOrDefault() == "--null-input-driver")
        {
            SetStdHandle(-10, 0);
            return PackageProcess.RunConsole(args[1], ["0"]);
        }
        var command = args.Skip(4).ToArray();
        if (command.FirstOrDefault() == "hold")
        {
            var childStart = new ProcessStartInfo(Environment.ProcessPath!) { UseShellExecute = false, CreateNoWindow = true };
            childStart.ArgumentList.Add("--descendant");
            using var child = Process.Start(childStart)!;
            Console.WriteLine(JsonSerializer.Serialize(new { pid = Environment.ProcessId, child = child.Id }));
            Console.Out.Flush();
            Thread.Sleep(Timeout.Infinite);
            return 0;
        }
        if (command.FirstOrDefault() == "cancel")
        {
            using var cancelled = new ManualResetEventSlim();
            Console.CancelKeyPress += (_, received) => { received.Cancel = true; cancelled.Set(); };
            File.WriteAllText(command[1], "ready");
            return cancelled.Wait(TimeSpan.FromSeconds(15)) ? 130 : 99;
        }
        if (command.FirstOrDefault() == "stream")
        {
            var bytes = Encoding.UTF8.GetBytes(new string('x', 8192) + "\n");
            while (WriteFile(GetStdHandle(-11), bytes, (uint)bytes.Length, out _, 0)) { }
            return 0;
        }
        Console.Error.WriteLine("stderr: café 東京");
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            args,
            cwd = Environment.CurrentDirectory,
            stdin = Console.In.ReadToEnd(),
            stdin_valid = GetStdHandle(-10) != 0 && GetStdHandle(-10) != -1,
            config = Environment.GetEnvironmentVariable("ROLEBAND_CLI_CONFIG"),
            host = Environment.GetEnvironmentVariable("CODEX_THREAD_ID"),
            pythonpath = Environment.GetEnvironmentVariable("PYTHONPATH"),
        }));
        return command.Length == 0 ? 0 : int.Parse(command[0]);
    }

    static int CancelDriver(string executable, string ready)
    {
        FreeConsole();
        if (!AllocConsole()) return 96;
        ShowWindow(GetConsoleWindow(), 0);
        // A process started in a new process group, as CI runners start their steps, ignores Ctrl+C, and its children
        // inherit that. The command must get Ctrl+C as a person's console delivers it, so ordinary handling is restored.
        if (!SetConsoleCtrlHandler(null, false)) return 93;
        Handler handled = _ => true;
        if (!SetConsoleCtrlHandler(handled, true)) return 97;
        var start = new ProcessStartInfo(executable) { UseShellExecute = false };
        start.ArgumentList.Add("cancel");
        start.ArgumentList.Add(ready);
        using var process = Process.Start(start)!;
        try
        {
            var deadline = Stopwatch.StartNew();
            while (!File.Exists(ready) && !process.HasExited && deadline.Elapsed < TimeSpan.FromSeconds(10)) Thread.Sleep(10);
            if (!File.Exists(ready)) return 98;
            if (!GenerateConsoleCtrlEvent(0, 0)) return 95;
            if (!process.WaitForExit(10_000)) return 94;
            return process.ExitCode;
        }
        finally
        {
            if (!process.HasExited) { process.Kill(entireProcessTree: true); process.WaitForExit(); }
            GC.KeepAlive(handled);
        }
    }

    delegate bool Handler(uint control);
    [DllImport("kernel32.dll")]
    static extern bool FreeConsole();
    [DllImport("kernel32.dll")]
    static extern bool AllocConsole();
    [DllImport("kernel32.dll")]
    static extern nint GetConsoleWindow();
    [DllImport("user32.dll")]
    static extern bool ShowWindow(nint window, int command);
    [DllImport("kernel32.dll")]
    static extern bool SetConsoleCtrlHandler(Handler? handler, bool add);
    [DllImport("kernel32.dll")]
    static extern bool GenerateConsoleCtrlEvent(uint control, uint group);
    [DllImport("kernel32.dll")]
    static extern nint GetStdHandle(int standard);
    [DllImport("kernel32.dll")]
    static extern bool SetStdHandle(int standard, nint handle);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool WriteFile(nint handle, byte[] buffer, uint size, out uint written, nint overlapped);
}
