using System.Net;
using System.Net.Sockets;

namespace RoleBand.EngineHost.Tests;

internal static class TestPorts
{
    /// <summary>A loopback port free at this moment that browsers open, on both loopbacks where the system has two.</summary>
    public static int Free()
    {
        while (true)
        {
            var probe = new TcpListener(IPAddress.Loopback, 0);
            probe.Start();
            try
            {
                var port = ((IPEndPoint)probe.LocalEndpoint).Port;
                if (BrowserPort.Usable(port) && FreeOnIPv6(port)) return port;
            }
            finally { probe.Stop(); }
        }
    }

    /// <summary>A free port whose next two are free as well: while the engine waits for it, the engine has a port to offer,
    /// and another to offer when that one is busy too. It lies below Windows' dynamic range, where Windows reserves blocks
    /// of ports as long as the engine's whole search (<see cref="BrowserPort.SearchSpan"/>): the engine has nothing to offer
    /// for a port right before such a block.</summary>
    public static int FreeWithNextTwo()
    {
        while (true)
        {
            var port = Random.Shared.Next(20000, 48000);
            if (Enumerable.Range(port, 3).All(next => BrowserPort.Usable(next) && FreeOnIPv4(next) && FreeOnIPv6(next))) return port;
        }
    }

    private static bool FreeOnIPv4(int port)
    {
        try
        {
            using var probe = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp) { ExclusiveAddressUse = true };
            probe.Bind(new IPEndPoint(IPAddress.Loopback, port));
            return true;
        }
        catch (SocketException)
        {
            return false;
        }
    }

    // The engine binds a port on both loopbacks, so a port held on ::1 alone is busy to it.
    private static bool FreeOnIPv6(int port)
    {
        try
        {
            using var probe = new Socket(AddressFamily.InterNetworkV6, SocketType.Stream, ProtocolType.Tcp) { ExclusiveAddressUse = true };
            probe.Bind(new IPEndPoint(IPAddress.IPv6Loopback, port));
            return true;
        }
        catch (SocketException error) when (error.SocketErrorCode is SocketError.AddressNotAvailable or SocketError.AddressFamilyNotSupported)
        {
            return true;
        }
        catch (SocketException)
        {
            return false;
        }
    }
}
