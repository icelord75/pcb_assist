#pragma once
// The input and paths stay relative to the KiCad grid origin. Only the
// internal indices use a compact rectangle with a blocked stencil halo.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#undef near
#undef far
#else
#include <sys/resource.h>
#endif

namespace field {
inline int W, H, N, M, originX, originY;
inline std::array<int, 8> dirs;

// Unit steps in the order of dirs.
constexpr int sx[]={1,1,0,-1,-1,-1,0,1}, sy[]={0,1,1,1,0,-1,-1,-1};
// Whether a diagonal step from (i,j) comes closer to (0,0) than reach halfway, however far its ends are.
inline bool between(int i,int j,double reach) {
    for (int k=1;k<8;k+=2)
        if (i*sx[k]+j*sy[k]==-1 && std::abs(i*sy[k]-j*sx[k])/std::sqrt(2.)<reach) return true;
    return false;
}

inline std::uint64_t available_bytes() {
    using Size = std::uint64_t;
    Size available = std::numeric_limits<Size>::max();
#ifdef _WIN32
    MEMORYSTATUSEX status{};
    status.dwLength=sizeof(status);
    if(!GlobalMemoryStatusEx(&status))throw std::runtime_error("Cannot read available memory");
    available=std::min(status.ullAvailPhys,status.ullAvailVirtual);
#else
    std::ifstream mem("/proc/meminfo");
    std::string key, unit;
    Size kb;
    while (mem >> key >> kb >> unit) {
        if (key == "MemAvailable:") { available = kb * 1024; break; }
    }
    std::ifstream cap("/sys/fs/cgroup/memory.max"), usage("/sys/fs/cgroup/memory.current");
    Size limit, used;
    if (cap >> limit && usage >> used)
        available = std::min(available, limit > used ? limit - used : Size(0));
    rlimit bound{};
    if (getrlimit(RLIMIT_AS, &bound) == 0 && bound.rlim_cur != RLIM_INFINITY)
        available = std::min(available, Size(bound.rlim_cur));
#endif
    return available;
}

inline void setup(double left, double right, double top, double bottom,
                  int halo, std::uint64_t bytes_per_point, int states=4) {
    // KiCad uses integer nm. Avoid rounding a boundary to the wrong tick.
    for (double mm : {left, right, top, bottom})
        if (!std::isfinite(mm) || std::abs(mm * 20) > INT32_MAX / 4)
            throw std::runtime_error("Invalid grid coordinates");
    if (left >= right || top >= bottom)
        throw std::runtime_error("Empty board bounds");
    originX = int(std::floor(left * 20 + 1e-8)) - halo;
    originY = int(std::floor(top * 20 + 1e-8)) - halo;
    W = int(std::ceil(right * 20 - 1e-8)) - originX + 1 + halo;
    H = int(std::ceil(bottom * 20 - 1e-8)) - originY + 1 + halo;
    const auto count = std::uint64_t(W) * H;
    std::cerr << "grid " << W << " x " << H << " ticks, board "
              << right-left << " x " << bottom-top << " mm, halo " << halo << "\n";
    // Path compression doubles a flat index, offsets can span all layers.
    if (states<2 || states>9 || count > std::uint64_t(INT32_MAX)/(2*states))
        throw std::runtime_error("Grid index overflow for this outline at 0.05 mm");
    const auto bytes = count * bytes_per_point;
    const auto available = available_bytes();
    std::cerr << "Grid arrays: " << (bytes+1048575)/1048576 << " MiB\n";
    if (bytes > available - available/4)
        throw std::runtime_error("Not enough available memory for grid arrays and search");
    N = int(count);
    M = states*N;
    dirs = {1,W+1,W,W-1,-1,-W-1,-W,1-W};
}

inline bool anchor(int &i, int &j) {
    auto x = std::int64_t(i)-originX, y = std::int64_t(j)-originY;
    if (x < 2 || x >= W-2 || y < 2 || y >= H-2) return false;
    i = int(x);
    j = int(y);
    return true;
}

inline bool localize(double &x, double &y, double &u, double &v) {
    x -= originX; u -= originX; y -= originY; v -= originY;
    for (double q : {x,y,u,v})
        if (!std::isfinite(q) || std::abs(q) > INT32_MAX/2) return false;
    return true;
}
} // namespace field
