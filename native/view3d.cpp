// Orthographic, two-sided triangle renderer for the desktop and headless tests.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

extern "C" void draw(uint32_t *image, int w, int h, const float *mesh, int count,
                     float yaw, float tilt, float scale, float ox, float oy) {
    if (w<=0 || h<=0 || w>8192 || h>8192) return;
    std::vector<float> z;
    try { z.assign(size_t(w)*h, -INFINITY); } catch (...) { return; }
    const float c=std::cos(yaw), s=std::sin(yaw), u=std::cos(tilt), v=std::sin(tilt);
    for (int i=0; i<count; ++i,mesh+=12) {
        float x[3],y[3],d[3];
        for (int j=0;j<3;++j) {
            auto p=mesh+3*j;
            float t=s*p[0]+c*p[1];
            x[j]=ox+scale*(c*p[0]-s*p[1]);
            y[j]=oy+scale*(u*t-v*p[2]);
            d[j]=scale*(v*t+u*p[2]);
        }
        float ax=x[1]-x[0], ay=y[1]-y[0], az=d[1]-d[0];
        float bx=x[2]-x[0], by=y[2]-y[0], bz=d[2]-d[0];
        float nx=ay*bz-az*by, ny=az*bx-ax*bz, nz=ax*by-ay*bx;
        if (std::abs(nz)<1e-6f || !std::isfinite(nz)) continue;
        int l=std::clamp(std::ceil(std::min({x[0],x[1],x[2]})),0.f,float(w));
        int r=std::clamp(std::floor(std::max({x[0],x[1],x[2]})),-1.f,float(w-1));
        int a=std::clamp(std::ceil(std::min({y[0],y[1],y[2]})),0.f,float(h));
        int b=std::clamp(std::floor(std::max({y[0],y[1],y[2]})),-1.f,float(h-1));
        if (l>r || a>b) continue;
        float light=(-.36f*nx-.52f*ny+.77f*nz)*std::copysign(1.f,nz)
                     /std::sqrt(nx*nx+ny*ny+nz*nz);
        float shade=.51f+.63f*std::max(0.f,light);
        auto channel=[&](int j){return uint32_t(std::clamp(mesh[j]*shade,0.f,255.f));};
        uint32_t rgb=0xff000000u | (channel(9)<<16) | (channel(10)<<8) | channel(11);
        float inv=1.f/nz;
        for(int row=a;row<=b;++row) {
            float dy=row-y[0];
            for(int col=l;col<=r;++col) {
                float dx=col-x[0];
                float p=(dx*by-dy*bx)*inv, q=(dy*ax-dx*ay)*inv;
                if(p<-.00001f || q<-.00001f || p+q>1.00001f) continue;
                int idx=row*w+col;
                float depth=d[0]+p*az+q*bz;
                if(depth>z[idx]) { z[idx]=depth; image[idx]=rgb; }
            }
        }
    }
}
