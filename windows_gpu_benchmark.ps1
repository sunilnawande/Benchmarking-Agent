$ErrorActionPreference = 'Stop'

function Emit-Json($Object) {
    $Object | ConvertTo-Json -Depth 8 -Compress
}

$started = (Get-Date).ToUniversalTime().ToString('o')
$gpuList = @(Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, VideoProcessor, AdapterRAM, PNPDeviceID)
$gpu = if ($gpuList.Count -gt 0) { $gpuList[0] } else { $null }
$os = Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, OSArchitecture

$csharp = @'
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;

public class D3D11GpuBenchmark {
    [DllImport("d3d11.dll")]
    static extern int D3D11CreateDevice(
        IntPtr pAdapter, int DriverType, IntPtr Software, uint Flags,
        IntPtr pFeatureLevels, uint FeatureLevels, uint SDKVersion,
        out IntPtr ppDevice, out int pFeatureLevel, out IntPtr ppImmediateContext);

    [DllImport("d3dcompiler_47.dll", CharSet = CharSet.Ansi)]
    static extern int D3DCompile(
        string src, IntPtr srcLen, string name, IntPtr defines, IntPtr include,
        string entry, string target, uint flags1, uint flags2, out IntPtr code, out IntPtr err);

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct DXGI_ADAPTER_DESC {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)]
        public string Description;
        public uint VendorId;
        public uint DeviceId;
        public uint SubSysId;
        public uint Revision;
        public UIntPtr DedicatedVideoMemory;
        public UIntPtr DedicatedSystemMemory;
        public UIntPtr SharedSystemMemory;
        public long AdapterLuid;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_BUFFER_DESC {
        public uint ByteWidth; public uint Usage; public uint BindFlags;
        public uint CPUAccessFlags; public uint MiscFlags; public uint StructureByteStride;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_SUBRESOURCE_DATA { public IntPtr pSysMem; public uint SysMemPitch; public uint SysMemSlicePitch; }

    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_MAPPED_SUBRESOURCE { public IntPtr pData; public uint RowPitch; public uint DepthPitch; }

    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int FnGetAdapter(IntPtr self, out IntPtr adapter);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int FnGetDesc(IntPtr self, out DXGI_ADAPTER_DESC desc);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate IntPtr FnBlobPtr(IntPtr self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate UIntPtr FnBlobSize(IntPtr self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int FnCreateBuffer(IntPtr self, ref D3D11_BUFFER_DESC desc, IntPtr init, out IntPtr buf);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int FnCreateUAV(IntPtr self, IntPtr res, IntPtr desc, out IntPtr uav);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int FnCreateCS(IntPtr self, IntPtr bytecode, UIntPtr len, IntPtr linkage, out IntPtr cs);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void FnCSSetShader(IntPtr self, IntPtr cs, IntPtr cls, uint numCls);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void FnCSSetUAV(IntPtr self, uint start, uint num, ref IntPtr uavs, ref uint counts);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void FnDispatch(IntPtr self, uint x, uint y, uint z);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void FnCopyResource(IntPtr self, IntPtr dst, IntPtr src);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int FnMap(IntPtr self, IntPtr res, uint sub, uint mapType, uint mapFlags, out D3D11_MAPPED_SUBRESOURCE mapped);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void FnUnmap(IntPtr self, IntPtr res, uint sub);

    static T VFn<T>(IntPtr obj, int slot) {
        return Marshal.GetDelegateForFunctionPointer<T>(Marshal.ReadIntPtr(Marshal.ReadIntPtr(obj), slot * IntPtr.Size));
    }

    public static string Run() {
        IntPtr dev, ctx;
        int fl;
        int hr = D3D11CreateDevice(IntPtr.Zero, 1, IntPtr.Zero, 0, IntPtr.Zero, 0, 7, out dev, out fl, out ctx);
        if (hr != 0) return "ERR|D3D11CreateDevice=0x" + hr.ToString("X");

        string adapterName = "";
        double dedicatedMib = 0.0;
        double sharedMib = 0.0;
        Guid iidDxgiDev = new Guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c");
        IntPtr dxgiDev;
        if (Marshal.QueryInterface(dev, ref iidDxgiDev, out dxgiDev) == 0) {
            IntPtr adapter;
            if (VFn<FnGetAdapter>(dxgiDev, 7)(dxgiDev, out adapter) == 0) {
                DXGI_ADAPTER_DESC desc;
                if (VFn<FnGetDesc>(adapter, 8)(adapter, out desc) == 0) {
                    adapterName = (desc.Description ?? "").Trim();
                    dedicatedMib = Math.Round(desc.DedicatedVideoMemory.ToUInt64() / (1024.0 * 1024.0), 1);
                    sharedMib = Math.Round(desc.SharedSystemMemory.ToUInt64() / (1024.0 * 1024.0), 1);
                }
                Marshal.Release(adapter);
            }
            Marshal.Release(dxgiDev);
        }

        const int computeElems = 524288;
        const int loopOps = 2048;
        const int computeIters = 40;
        uint computeBytes = (uint)(computeElems * 4);
        float[] initArr = new float[computeElems];
        for (int i = 0; i < computeElems; i++) initArr[i] = 1.0f;
        GCHandle hInit = GCHandle.Alloc(initArr, GCHandleType.Pinned);
        D3D11_SUBRESOURCE_DATA sub = new D3D11_SUBRESOURCE_DATA { pSysMem = hInit.AddrOfPinnedObject() };
        IntPtr pSub = Marshal.AllocHGlobal(Marshal.SizeOf(sub));
        Marshal.StructureToPtr(sub, pSub, false);

        var gpuDesc = new D3D11_BUFFER_DESC { ByteWidth = computeBytes, Usage = 0, BindFlags = 0x80, CPUAccessFlags = 0, MiscFlags = 0x40, StructureByteStride = 4 };
        var stgDesc = new D3D11_BUFFER_DESC { ByteWidth = computeBytes, Usage = 3, BindFlags = 0, CPUAccessFlags = 0x20000, MiscFlags = 0x40, StructureByteStride = 4 };
        IntPtr gpuBuf, stgBuf;
        hr = VFn<FnCreateBuffer>(dev, 3)(dev, ref gpuDesc, pSub, out gpuBuf);
        Marshal.FreeHGlobal(pSub);
        hInit.Free();
        if (hr != 0) { Marshal.Release(ctx); Marshal.Release(dev); return "ERR|CreateBuffer=0x" + hr.ToString("X"); }

        hr = VFn<FnCreateBuffer>(dev, 3)(dev, ref stgDesc, IntPtr.Zero, out stgBuf);
        if (hr != 0) { Marshal.Release(gpuBuf); Marshal.Release(ctx); Marshal.Release(dev); return "ERR|CreateStg=0x" + hr.ToString("X"); }

        IntPtr uav;
        hr = VFn<FnCreateUAV>(dev, 8)(dev, gpuBuf, IntPtr.Zero, out uav);
        if (hr != 0) { Marshal.Release(stgBuf); Marshal.Release(gpuBuf); Marshal.Release(ctx); Marshal.Release(dev); return "ERR|CreateUAV=0x" + hr.ToString("X"); }

        string hlsl = "RWStructuredBuffer<float> buf : register(u0); [numthreads(256,1,1)] void main(uint3 id : SV_DispatchThreadID){ float x = buf[id.x]; [loop] for(int i=0;i<2048;i++){ x = x * 1.00001f + 0.00001f; } buf[id.x] = x; }";
        IntPtr blob, err;
        hr = D3DCompile(hlsl, (IntPtr)hlsl.Length, "cs", IntPtr.Zero, IntPtr.Zero, "main", "cs_5_0", 0, 0, out blob, out err);
        if (err != IntPtr.Zero) Marshal.Release(err);
        if (hr != 0) { Marshal.Release(uav); Marshal.Release(stgBuf); Marshal.Release(gpuBuf); Marshal.Release(ctx); Marshal.Release(dev); return "ERR|D3DCompile=0x" + hr.ToString("X"); }

        IntPtr cs;
        hr = VFn<FnCreateCS>(dev, 18)(dev, VFn<FnBlobPtr>(blob, 3)(blob), VFn<FnBlobSize>(blob, 4)(blob), IntPtr.Zero, out cs);
        Marshal.Release(blob);
        if (hr != 0) { Marshal.Release(uav); Marshal.Release(stgBuf); Marshal.Release(gpuBuf); Marshal.Release(ctx); Marshal.Release(dev); return "ERR|CreateCS=0x" + hr.ToString("X"); }

        var setShader = VFn<FnCSSetShader>(ctx, 69);
        var setUav = VFn<FnCSSetUAV>(ctx, 68);
        var dispatch = VFn<FnDispatch>(ctx, 41);
        var copy = VFn<FnCopyResource>(ctx, 47);
        var map = VFn<FnMap>(ctx, 14);
        var unmap = VFn<FnUnmap>(ctx, 15);

        uint initCnt = 0;
        uint groups = (uint)(computeElems / 256);
        setShader(ctx, cs, IntPtr.Zero, 0);
        setUav(ctx, 0, 1, ref uav, ref initCnt);

        // Warmup dispatch and verify GPU math result
        dispatch(ctx, groups, 1, 1);
        copy(ctx, stgBuf, gpuBuf);
        D3D11_MAPPED_SUBRESOURCE mapped;
        hr = map(ctx, stgBuf, 0, 1, 0, out mapped);
        if (hr != 0) { Marshal.Release(cs); Marshal.Release(uav); Marshal.Release(stgBuf); Marshal.Release(gpuBuf); Marshal.Release(ctx); Marshal.Release(dev); return "ERR|Map=0x" + hr.ToString("X"); }
        float checkVal = (float)Marshal.PtrToStructure(mapped.pData, typeof(float));
        unmap(ctx, stgBuf, 0);

        var sw = Stopwatch.StartNew();
        for (int k = 0; k < computeIters; k++) dispatch(ctx, groups, 1, 1);
        copy(ctx, stgBuf, gpuBuf);
        map(ctx, stgBuf, 0, 1, 0, out mapped);
        unmap(ctx, stgBuf, 0);
        sw.Stop();

        double totalFlops = (double)computeElems * loopOps * 2.0 * computeIters;
        double gflops = totalFlops / sw.Elapsed.TotalSeconds / 1e9;

        // Larger 16 MiB staging copy benchmark for GPU->CPU transfer rate
        const uint copyBytes = 16 * 1024 * 1024;
        var cpGpuDesc = new D3D11_BUFFER_DESC { ByteWidth = copyBytes, Usage = 0, BindFlags = 0x80, CPUAccessFlags = 0, MiscFlags = 0x40, StructureByteStride = 4 };
        var cpStgDesc = new D3D11_BUFFER_DESC { ByteWidth = copyBytes, Usage = 3, BindFlags = 0, CPUAccessFlags = 0x20000, MiscFlags = 0x40, StructureByteStride = 4 };
        IntPtr cpGpu, cpStg;
        double readbackMibs = 0.0;
        if (VFn<FnCreateBuffer>(dev, 3)(dev, ref cpGpuDesc, IntPtr.Zero, out cpGpu) == 0) {
            if (VFn<FnCreateBuffer>(dev, 3)(dev, ref cpStgDesc, IntPtr.Zero, out cpStg) == 0) {
                copy(ctx, cpStg, cpGpu);
                map(ctx, cpStg, 0, 1, 0, out mapped);
                unmap(ctx, cpStg, 0);
                var swCopy = Stopwatch.StartNew();
                for (int k = 0; k < 10; k++) {
                    copy(ctx, cpStg, cpGpu);
                    map(ctx, cpStg, 0, 1, 0, out mapped);
                    unmap(ctx, cpStg, 0);
                }
                swCopy.Stop();
                readbackMibs = ((double)copyBytes * 10.0 / (1024.0 * 1024.0)) / swCopy.Elapsed.TotalSeconds;
                Marshal.Release(cpStg);
            }
            Marshal.Release(cpGpu);
        }

        Marshal.Release(cs);
        Marshal.Release(uav);
        Marshal.Release(stgBuf);
        Marshal.Release(gpuBuf);
        Marshal.Release(ctx);
        Marshal.Release(dev);

        string flText = ((fl >> 12) & 0xF) + "." + ((fl >> 8) & 0xF);
        return string.Format(
            System.Globalization.CultureInfo.InvariantCulture,
            "OK|{0}|{1}|{2:F1}|{3:F1}|{4:F4}|{5:F2}|{6:F1}|{7:F1}",
            adapterName, flText, dedicatedMib, sharedMib, checkVal, sw.Elapsed.TotalMilliseconds, gflops, readbackMibs
        );
    }
}
'@

$benchStatus = 'unavailable'
$benchError = $null
$metrics = [ordered]@{}
try {
    Add-Type -TypeDefinition $csharp
    $raw = [D3D11GpuBenchmark]::Run()
    if ($raw -like 'OK|*') {
        $parts = $raw.Split('|')
        $checkVal = [double]$parts[5]
        if ([Math]::Abs($checkVal - 1.0414) -le 0.01) {
            $benchStatus = 'success'
            $metrics = [ordered]@{
                adapter_name = $parts[1]
                feature_level = $parts[2]
                dedicated_vram_mib = [double]$parts[3]
                shared_system_memory_mib = [double]$parts[4]
                verified_math_sample = $checkVal
                compute_duration_ms = [double]$parts[6]
                compute_gflops = [double]$parts[7]
                buffer_readback_mibs = [double]$parts[8]
            }
        } else {
            $benchStatus = 'failed'
            $benchError = "Shader verification mismatch: expected ~1.0414, got $checkVal"
        }
    } else {
        $benchStatus = 'unavailable'
        $benchError = $raw
    }
} catch {
    $benchStatus = 'failed'
    $benchError = $_.Exception.Message
}

$result = [ordered]@{
    timestamp = $started
    benchmark = 'gpu_d3d'
    benchmark_name = 'Windows Direct3D 11 GPU Compute'
    environment = 'Windows native (Direct3D 11 Hardware)'
    status = $benchStatus
    gpu = $gpu
    operating_system = $os
    config = [ordered]@{
        api = 'Direct3D 11'
        shader_target = 'cs_5_0'
        driver_type = 'D3D_DRIVER_TYPE_HARDWARE'
        compute_elements = 524288
        fma_ops_per_element = 2048
        compute_iterations = 40
        readback_buffer_mib = 16
        admin_required = $false
    }
    metrics = $metrics
    error = $benchError
    note = 'No-admin Windows Direct3D 11 hardware compute shader and staging readback measurement.'
}
Emit-Json $result
