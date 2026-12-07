using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;

namespace RoleBand.EngineHost;

public static class PackageProcess
{
    private const string ContextArgument = "--package-process-tree";
    private const int NoPackage = 15700;
    private const int InsufficientBuffer = 122;
    private const nuint DesktopAppPolicy = 0x00020012;
    private const int PreservePackageTree = 2;
    private const uint ExtendedStartupInfoPresent = 0x00080000;
    private const string ConsoleContext = "ROLEBAND_CONSOLE_PACKAGE_TREE";

    /// <param name="extra">Arguments the relaunched process needs that its command line does not carry,
    /// such as how this one was activated.</param>
    public static bool RelaunchIfNeeded(params string[] extra)
    {
        if (!IsPackaged()) return false;
        if (Environment.GetCommandLineArgs().Contains(ContextArgument)) return false;

        var command = new StringBuilder(Environment.CommandLine + " " + string.Join(" ", [.. extra, ContextArgument]));
        var process = Start(Environment.ProcessPath!, command, console: false);
        CloseHandle(process.Thread);
        CloseHandle(process.Process);
        return true;
    }

    public static int? RelaunchConsoleIfNeeded()
    {
        if (!IsPackaged() || Environment.GetEnvironmentVariable(ConsoleContext) == Environment.ProcessPath) return null;
        var previous = Environment.GetEnvironmentVariable(ConsoleContext);
        ProcessInfo process;
        try
        {
            // A private environment marker keeps every caller argument intact.
            Environment.SetEnvironmentVariable(ConsoleContext, Environment.ProcessPath);
            process = Start(Environment.ProcessPath!, new StringBuilder(Environment.CommandLine), console: true);
        }
        finally { Environment.SetEnvironmentVariable(ConsoleContext, previous); }
        return Wait(process);
    }

    public static int RunConsole(string executable, IEnumerable<string> arguments)
    {
        var command = new StringBuilder(string.Join(" ", new[] { executable }.Concat(arguments).Select(Quoted)));
        return Wait(Start(executable, command, console: true));
    }

    private static int Wait(ProcessInfo process)
    {
        CloseHandle(process.Thread);
        try
        {
            if (WaitForSingleObject(process.Process, uint.MaxValue) != 0) throw Error();
            if (!GetExitCodeProcess(process.Process, out var code)) throw Error();
            return unchecked((int)code);
        }
        finally { CloseHandle(process.Process); }
    }

    private static string Quoted(string argument)
    {
        var quoted = new StringBuilder("\"");
        var slashes = 0;
        foreach (var character in argument)
        {
            if (character == '\\') { slashes++; continue; }
            quoted.Append('\\', character == '"' ? 2 * slashes + 1 : slashes).Append(character);
            slashes = 0;
        }
        return quoted.Append('\\', 2 * slashes).Append('"').ToString();
    }

    private static bool IsPackaged()
    {
        uint length = 0;
        var identity = GetCurrentPackageFullName(ref length, 0);
        if (identity == NoPackage) return false;
        if (identity != InsufficientBuffer) throw new Win32Exception(identity);
        return true;
    }

    private static ProcessInfo Start(string executable, StringBuilder command, bool console)
    {
        using var handles = console ? new StandardHandles() : null;
        var packaged = IsPackaged();
        var count = (packaged ? 1 : 0) + (handles is { Count: > 0 } ? 1 : 0);
        nuint size = 0;
        if (count > 0) InitializeProcThreadAttributeList(0, count, 0, ref size);
        var attributes = count > 0 ? Marshal.AllocHGlobal(checked((int)size)) : 0;
        var policy = packaged ? Marshal.AllocHGlobal(sizeof(uint)) : 0;
        var handleList = handles is { Count: > 0 } ? Marshal.AllocHGlobal(handles.Count * nint.Size) : 0;
        var initialized = false;
        try
        {
            if (count > 0)
            {
                if (!InitializeProcThreadAttributeList(attributes, count, 0, ref size)) throw Error();
                initialized = true;
            }
            // Child processes otherwise break away and cannot execute files
            // protected by the package identity's conditional ACL.
            if (packaged)
            {
                Marshal.WriteInt32(policy, PreservePackageTree);
                if (!UpdateProcThreadAttribute(attributes, 0, DesktopAppPolicy, policy, sizeof(uint), 0, 0)) throw Error();
            }
            if (handleList != 0 && handles is not null)
            {
                Marshal.Copy(handles.All, 0, handleList, handles.Count);
                if (!UpdateProcThreadAttribute(attributes, 0, 0x00020002, handleList,
                                               (nuint)(handles.Count * nint.Size), 0, 0)) throw Error();
            }
            var startup = new StartupInfoEx
            {
                Info = new StartupInfo
                {
                    Size = (uint)(count > 0 ? Marshal.SizeOf<StartupInfoEx>() : Marshal.SizeOf<StartupInfo>()),
                    Flags = console ? 0x100u : 0,
                    Input = handles?.Input ?? 0,
                    Output = handles?.Output ?? 0,
                    Error = handles?.Error ?? 0,
                },
                Attributes = attributes,
            };
            var flags = (count > 0 ? ExtendedStartupInfoPresent : 0) | (console && GetConsoleWindow() == 0 ? 0x08000000u : 0);
            if (!CreateProcess(executable, command, 0, 0, handleList != 0, flags, 0, null, ref startup, out var process))
                throw Error();
            return process;
        }
        finally
        {
            if (initialized) DeleteProcThreadAttributeList(attributes);
            Marshal.FreeHGlobal(policy);
            Marshal.FreeHGlobal(handleList);
            Marshal.FreeHGlobal(attributes);
        }
    }

    private sealed class StandardHandles : IDisposable
    {
        private readonly List<nint> owned = [];
        public nint Input { get; }
        public nint Output { get; }
        public nint Error { get; }
        public int Count => owned.Count;
        public nint[] All => [.. owned];

        public StandardHandles()
        {
            try { Input = Copy(-10); Output = Copy(-11); Error = Copy(-12); }
            catch { Dispose(); throw; }
        }

        private nint Copy(int standard)
        {
            var handle = GetStdHandle(standard);
            var temporary = handle == 0 || handle == -1;
            if (temporary)
            {
                handle = CreateFile("NUL", standard == -10 ? 0x80000000u : 0x40000000u, 3, 0, 3, 0x80, 0);
                if (handle == -1) throw PackageProcess.Error();
            }
            nint copy;
            try
            {
                if (!DuplicateHandle(GetCurrentProcess(), handle, GetCurrentProcess(), out copy, 0, true, 2))
                    throw PackageProcess.Error();
            }
            finally { if (temporary) CloseHandle(handle); }
            owned.Add(copy);
            return copy;
        }

        public void Dispose() { foreach (var handle in owned) CloseHandle(handle); }
    }

    private static Win32Exception Error() => new(Marshal.GetLastWin32Error());

    [StructLayout(LayoutKind.Sequential)]
    private struct StartupInfo
    {
        public uint Size;
        public nint Reserved, Desktop, Title;
        public uint X, Y, Width, Height, XChars, YChars, Fill, Flags;
        public ushort ShowWindow, ReservedLength;
        public nint ReservedBytes, Input, Output, Error;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct StartupInfoEx { public StartupInfo Info; public nint Attributes; }

    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessInfo { public nint Process, Thread; public uint ProcessId, ThreadId; }

    [DllImport("kernel32.dll", ExactSpelling = true)]
    private static extern int GetCurrentPackageFullName(ref uint length, nint name);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool InitializeProcThreadAttributeList(nint list, int count, uint flags, ref nuint size);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool UpdateProcThreadAttribute(nint list, uint flags, nuint attribute, nint value, nuint size, nint previous, nint returned);
    [DllImport("kernel32.dll")]
    private static extern void DeleteProcThreadAttributeList(nint list);
    [DllImport("kernel32.dll", EntryPoint = "CreateProcessW", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CreateProcess(string application, StringBuilder command, nint processAttributes, nint threadAttributes,
        [MarshalAs(UnmanagedType.Bool)] bool inherit, uint flags, nint environment, string? directory, ref StartupInfoEx startup, out ProcessInfo process);
    [DllImport("kernel32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CloseHandle(nint handle);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint WaitForSingleObject(nint handle, uint milliseconds);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetExitCodeProcess(nint process, out uint code);
    [DllImport("kernel32.dll")]
    private static extern nint GetStdHandle(int standard);
    [DllImport("kernel32.dll")]
    private static extern nint GetConsoleWindow();
    [DllImport("kernel32.dll")]
    private static extern nint GetCurrentProcess();
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool DuplicateHandle(nint sourceProcess, nint source, nint targetProcess,
        out nint target, uint access, [MarshalAs(UnmanagedType.Bool)] bool inherit, uint options);
    [DllImport("kernel32.dll", EntryPoint = "CreateFileW", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern nint CreateFile(string name, uint access, uint share, nint attributes, uint disposition, uint flags, nint template);
}
