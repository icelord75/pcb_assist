#pragma once
#include "grid_field.h"
#include <vector>
#include <unordered_map>

// Ring coordinates use the same 50 um ticks as pads. Scan lines use even/odd
// fill, so the winding of cutouts does not matter.
namespace contour {
using namespace field;
struct Point { double x,y; };
inline std::vector<std::vector<Point>> rings;
inline double tolerance=0;
inline bool read(std::istream &in,bool plane=false) {
    int n;
    double err;
    if(!(in>>err>>n)||!(err>=0&&err<=5)||n<3)return false;
    tolerance=std::max(tolerance,err);
    rings.emplace_back();
    for(int i=0;i<n;i++){
        double x,y;
        if(!(in>>x>>y))return false;
        x-=originX; y-=originY;
        if(!std::isfinite(x)||!std::isfinite(y))return false;
        if(!plane&&!(x>=0&&x<W&&y>=0&&y<H))return false;
        rings.back().push_back({x,y});
    }
    return true;
}
inline std::unordered_map<int,unsigned char> blocked[3];
inline bool permitted(int kind,int p,int j){
    auto &m=blocked[kind];
    auto it=m.find(p%N);
    return it==m.end() || !(it->second&(1<<j));
}

template<class Stop>
void apply(std::vector<double> tracks,double via,Stop stop){
    if(rings.empty())return; // old rectangular input format
    for(double &r:tracks)r=(r+tolerance)*20;
    via=(via+tolerance)*20;
    const double reach=std::max(via,*std::max_element(tracks.begin(),tracks.end()))+2;
    std::vector<std::vector<double>> rows(H);
    auto exclude=[&](int p){
        for(int k=0;k<int(tracks.size());k++){stop(k,p,false);stop(k,p,true);}
    };
    for(auto &ring:rings)for(size_t i=0;i<ring.size();i++){
        Point a=ring[i], b=ring[(i+1)%ring.size()];
        double dx=b.x-a.x,dy=b.y-a.y,len=dx*dx+dy*dy;
        if(!len)continue;
        for(int y=std::ceil(std::min(a.y,b.y));y<std::max(a.y,b.y);y++)
            rows[y].push_back(a.x+(y-a.y)*dx/dy);
        // Restrict each scanline to a strip around the segment, including
        // the end caps. Avoid a full bounding-box scan for long diagonals.
        for(int y=std::max(0,int(std::min(a.y,b.y)-reach));y<=std::min(H-1,int(std::max(a.y,b.y)+reach));y++){
            auto xAt=[&](double h){return a.x+dx*std::clamp((h-a.y)/dy,0.,1.);};
            double lo=dy?xAt(y-reach):a.x,hi=dy?xAt(y+reach):b.x;
            if(lo>hi)std::swap(lo,hi);
            for(int x=std::max(0,int(lo-reach));x<=std::min(W-1,int(hi+reach));x++){
                int p=x+W*y;
                double u=x-a.x,v=y-a.y;
                double t=std::clamp((u*dx+v*dy)/len,0.,1.);
                double d=std::hypot(u-dx*t,v-dy*t);
                for(int k=0;k<int(tracks.size());k++){
                    if(d<via-1e-5)stop(k,p,true);
                    double r=tracks[k]-1e-5;
                    if(d<r){stop(k,p,false);continue;}
                    // Both ends of a step must clear every contour segment.
                    // A crossing would put one end within sqrt(2)/2 ticks
                    // of the edge, less than the minimum allowed clearance.
                    // The only other possible minimum is vertex-to-step.
                    if(u*u+v*v>r*r+2.0001)continue;
                    for(int j=0;j<8;j++){
                        static constexpr int sx[]={1,1,0,-1,-1,-1,0,1};
                        static constexpr int sy[]={0,1,1,1,0,-1,-1,-1};
                        double f=-(u*sx[j]+v*sy[j])/(j%2?2.:1.);
                        if(f>0&&f<1&&std::hypot(u+f*sx[j],v+f*sy[j])<r)
                            blocked[k][p]|=1<<j;
                    }
                }
            }
        }
    }
    for(int y=0;y<H;y++){
        auto &xs=rows[y];std::sort(xs.begin(),xs.end());
        if(xs.size()%2)throw std::runtime_error("Open outline");
        size_t i=0;
        for(int x=0;x<W;x++){
            while(i<xs.size()&&xs[i]<=x)i++;
            if(i%2==0)exclude(y*W+x);
        }
    }
}
} // namespace contour
