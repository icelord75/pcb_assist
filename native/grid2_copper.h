#pragma once
// Outer KiCad pad outlines, in grid ticks. Treat holes as filled obstacles.
namespace copper {
using Point=pair<double,double>;
inline double distanceTo(const vector<Point>& poly,double x,double y){
    bool inside=false;
    double nearest=numeric_limits<double>::infinity();
    for(size_t k=0,j=poly.size()-1;k<poly.size();j=k++){
        auto [a,b]=poly[j];auto [u,v]=poly[k];
        if((b>y)!=(v>y) && x<a+(u-a)*(y-b)/(v-b))inside=!inside;
        double dx=u-a,dy=v-b,s=dx*dx+dy*dy;
        double t=s?clamp(((x-a)*dx+(y-b)*dy)/s,0.,1.):0.;
        double px=x-a-t*dx,py=y-b-t*dy;
        nearest=min(nearest,px*px+py*py);
    }
    return inside?0.:sqrt(nearest)*pitch;
}
inline bool readPad(istream& in,bool mask){
    int id,l,n;
    if(!(in>>id>>l>>n)||n<3||n>256||(l!=0&&l!=2)||(id<1&&id!=-1))return false;
    vector<Point> poly(n);
    double x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;
    for(auto& [x,y]:poly){
        if(!(in>>x>>y)||!isfinite(x+y)||max(abs(x),abs(y))>1e7)return false;
        x-=originX;y-=originY;
        x0=min(x0,x);x1=max(x1,x);y0=min(y0,y);y1=max(y1,y);
    }
    if(x1<=x0||y1<=y0)return false;
    int span=ceil((max(radius,viaRadius)+gap+.12)/pitch)+2;
    for(int j=max(0,int(y0)-span);j<=min(H-1,int(y1)+span);++j)
    for(int i=max(0,int(x0)-span);i<=min(W-1,int(x1)+span);++i){
        double d=distanceTo(poly,i,j);
        auto &via=grid[at(i,j,3)];
        if(mask){
            auto protect=[id](Cell& c){if(!c.thermal)c.thermal=id;else if(c.thermal!=id)c.thermal=-1;};
            if(d<viaRadius+.05)protect(via);
            if(d<radius+.05)protect(grid[at(i,j,l)]);
            continue;
        }
        if(d<drillRadius+.09-eps)via.stop=-1;
        if(d<gap+viaRadius-eps)forbid(via,id);
        if(d<gap+radius+.004-eps)forbid(grid[at(i,j,l)],id);
    }
    return true;
}
}
