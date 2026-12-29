#pragma once
// Distance to the drill capsule, independently of the copper pad's shape/offset.
// whole() gets the capsule once: net, ends in ticks, radius of the hole and its copper clearance in mm.
inline void ignoreDrill(int,double,double,double,double,double,double) {}
template<class Check, class Whole=decltype(&ignoreDrill)>
bool readDrill(std::istream &in, double outer, Check check, Whole whole=ignoreDrill) {
    int id;
    double x,y,u,v,r,clearance,separation;
    if (!(in>>id>>x>>y>>u>>v>>r>>clearance>>separation) ||
        !(r>0 && r<=100 && clearance>=0 && clearance<=10 && separation>=0 && separation<=10)
        || !field::localize(x,y,u,v)) return false;
    whole(id,x,y,u,v,r,clearance);
    double dx=u-x, dy=v-y, ss=dx*dx+dy*dy;
    int span=std::ceil((r+outer+std::max(clearance,separation))*20)+2;
    for(int j=std::max(0,int(std::min(y,v))-span);j<=std::min(field::H-1,int(std::max(y,v))+span);j++)
    for(int i=std::max(0,int(std::min(x,u))-span);i<=std::min(field::W-1,int(std::max(x,u))+span);i++){
        double t=ss?std::clamp(((i-x)*dx+(j-y)*dy)/ss,0.,1.):0.;
        double d=std::hypot(i-x-t*dx,j-y-t*dy)*.05-r;
        check(i+field::W*j,id,d,clearance,separation);
    }
    return true;
}
