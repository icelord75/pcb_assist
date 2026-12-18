#pragma once
// Grid coordinates in ticks relative to the project origin. Edge.Cuts stays intact.
struct RouteArea {
    double x,y,r,b;
    bool enabled=false;
    bool read(std::istream& input){
        if(enabled || !(input>>x>>y>>r>>b))return false;
        enabled=std::isfinite(x)&&std::isfinite(y)&&std::isfinite(r)&&std::isfinite(b)&&x<r&&y<b;
        return enabled;
    }
    template<class Block>
    void mask(const std::vector<double>& radii,double via,Block block) const {
        if(!enabled)return;
        for(int p=0;p<field::N;++p){
            double u=p%field::W+field::originX,v=p/field::W+field::originY;
            double d=.05*std::min({u-x,r-u,v-y,b-v});
            for(int kind=0;kind<int(radii.size());++kind){
                if(d<=radii[kind]+1e-8)block(kind,p,false);
                if(d<=via+1e-8)block(kind,p,true);
            }
        }
    }
};
