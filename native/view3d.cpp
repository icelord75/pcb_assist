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

// Finite segment against a triangle, excluding tangential contact at endpoints.
namespace {
struct Point {
    double x,y,z;
    Point operator-(Point p) const {return {x-p.x,y-p.y,z-p.z};}
    Point cross(Point p) const {return {y*p.z-z*p.y,z*p.x-x*p.z,x*p.y-y*p.x};}
    double dot(Point p) const {return x*p.x+y*p.y+z*p.z;}
};
struct Face {
    Point v[3];
    float lo[3],hi[3];
    explicit Face(const float *p){
        for(int i=0;i<3;++i){
            v[i]={p[3*i],p[3*i+1],p[3*i+2]};
            lo[i]=std::min({p[i],p[i+3],p[i+6]});
            hi[i]=std::max({p[i],p[i+3],p[i+6]});
        }
    }
    bool pierces(const Face &other) const {
        Point e=v[1]-v[0], f=v[2]-v[0];
        for(int i=0;i<3;++i){
            Point a=other.v[i],d=other.v[(i+1)%3]-a;
            Point h=d.cross(f),s=a-v[0],q=s.cross(e);
            double det=e.dot(h);
            if(std::abs(det)<1e-12) continue;
            double u=s.dot(h)/det,b=d.dot(q)/det,t=f.dot(q)/det;
            if(u>1e-7 && b>1e-7 && u+b<1-1e-7 && t>1e-7 && t<1-1e-7) return true;
        }
        return false;
    }
};
}
extern "C" int intersects(const float* a,int n,const float* b,int m){
    for(int i=0;i<n;++i){
        Face x(a+i*12);
        for(int j=0;j<m;++j){
            Face y(b+j*12);
            bool apart=false;
            for(int k=0;k<3;++k)
                if(x.hi[k]<y.lo[k] || y.hi[k]<x.lo[k]) {apart=true;break;}
            if(!apart && (x.pierces(y)||y.pierces(x))) return 1;
        }
    }
    return 0;
}
