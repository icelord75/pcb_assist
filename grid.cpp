#include <bits/stdc++.h>
#include "grid_outline.h"
#include "area.h"
using namespace field;
using namespace std;
// Coordinates in 50 um ticks. 0..2 trace layers, 3 through vias.
int X(int p){return p%W;} int Y(int p){return p%N/W;}
int at(int x,int y,int z){return x+W*y+z*N;}
int oct(int p,int q){int x=abs(X(p)-X(q)),y=abs(Y(p)-Y(q));return 10*max(x,y)+4*min(x,y);}
double leftEdge,rightEdge,topEdge,bottomEdge;
struct Cell {int stop=0,used=0;int hist=0;};
vector<Cell> map0[3]; // signals, power, protected digital
vector<int> dist0,pre,goal,mark;
int stamp,pass;
struct Pad{int p;bool thru;string ref;};
#include "trial.h"
struct Net{
 int id,kind;string name;int priority=0; vector<Pad> pads;vector<int> tree,painted;vector<vector<int>> paths;
 int score=0;
};
vector<Net> nets;
vector<int> viaMask;
const double radius[]={.05,.075,.05};
const double gap[]={.11,.15,.11};
void forbid(Cell &c,int id){if(!c.stop)c.stop=id;else if(c.stop!=id)c.stop=-1;}
// Rasterize fixed obstacles. A cell can be free, owned by one net, or forbidden.
void shape(int id,int kind,int layer,double x,double y,double u,double v,double r,int rect,int special){
 double dx=u-x,dy=v-y,s=dx*dx+dy*dy;
 for(int j=max(0,int(min(y,v))-int(20*r)-21);j<=min(H-1,int(max(y,v))+int(20*r)+21);j++)
 for(int i=max(0,int(min(x,u))-int(20*r)-21);i<=min(W-1,int(max(x,u))+int(20*r)+21);i++){
  double t=s?clamp(((i-x)*dx+(j-y)*dy)/s,0.,1.):0;
  double a=rect?clamp(double(i),x,u):x+t*dx,b=rect?clamp(double(j),y,v):y+t*dy;
  double d=hypot(a-i,b-j)*.05-r;
  if(d>1)continue;
  int p=at(i,j,0);
  if(((rect || (x==u && y==v)) && d<.185-1e-6)||(!rect && layer==3 && d<.225-1e-6)) viaMask[p]=1;
  for(int k=0;k<3;k++){
   double g=max(gap[k],gap[kind]);
   if(k==2 && special==1)g=.45;
   if(special==2&&!rect)g=max(g,.18);
   if(d<max(g,layer==1||layer==3?.125:0.)+.225-1e-6)forbid(map0[k][p+3*N],id);
   if(d<max(g,layer==3?.125:0.)+radius[k]-1e-6)for(int l=0;l<3;l++)if(l==layer||layer==3)forbid(map0[k][p+l*N],id);
  }
 }
}
vector<int> stencil[3][4][3];
void init(){
 for(int a=0;a<3;a++)for(int b=0;b<3;b++)for(int l=0;l<4;l++)
 for(int h=0;h<4;h++)if(h==3||l==3||h==l)
 for(int j=-12;j<=12;j++)for(int i=-12;i<=12;i++){
  double d=(l==3?.225:radius[a])+(h==3?.225:radius[b])+max({gap[a],gap[b],(l==3&&h!=0&&h!=2)||(h==3&&l==1)?.125:0.});
  if(hypot(i,j)*.05<d-1e-6)stencil[a][l][b].push_back(i+W*j+N*(h-l));
 }
 for(int i=0;i<N;i++){
  double d=min({(X(i)+originX)*.05-leftEdge,rightEdge-(X(i)+originX)*.05,(Y(i)+originY)*.05-topEdge,bottomEdge-(Y(i)+originY)*.05});
  for(int k=0;k<3;k++)for(int l=0;l<4;l++)
   if(d<.25+(l==3?.225:radius[k])-1e-6 ||(l==3&&viaMask[i])) map0[k][i+l*N].stop=-1;
 }
}
void paint(Net &n,int val){
 for(int p:n.painted)for(int k=0;k<3;k++)
 for(int off:stencil[n.kind][p/N][k])if(unsigned(p+off)<M)map0[k][p+off].used+=val;
}
struct Step{int p,g,f;bool operator<(const Step &b)const{return f==b.f?g<b.g:f>b.f;}};
int cost(Cell c,int m){return c.hist+(c.used?m:0);}
bool ok(Cell c,int id){return !c.stop||c.stop==id;}
int penalty;
// In probe mode restrict GND terminations to the nominal In1 plane rings.
vector<vector<contour::Point>> plane;
bool onPlane(int p){
 bool inside=false;
 for(auto &r:plane)for(size_t i=0;i<r.size();i++){
  auto a=r[i],b=r[(i+1)%r.size()];
  if((a.y>Y(p))!=(b.y>Y(p)) && X(p)<a.x+(Y(p)-a.y)*(b.x-a.x)/(b.y-a.y))inside=!inside;
 }
 return plane.empty()||inside;
}
// Multi-source A* grows an ordered tree. Ground terminates at a plane via.
bool route(Net &n){
 n.tree.clear();n.paths.clear();n.painted.clear();
 Cell *grid=map0[n.kind].data();bool ground=n.name=="GND";
 vector<Pad> pads=n.pads;
 auto add=[&](Pad a){if(a.thru)for(int l=0;l<3;l++)n.tree.push_back(a.p%N+l*N);else n.tree.push_back(a.p);};
 if(!ground){add(pads.back());pads.pop_back();}
 while(!pads.empty()){
  int ix=0,dd=INT_MAX;
  if(!ground)for(int j=0;j<int(pads.size());j++)for(int p:n.tree){
   int d=oct(p,pads[j].p)+(pads[j].thru||p/N==pads[j].p/N?0:180);
   if(d<dd){dd=d;ix=j;}
  }
  Pad a=pads[ix];pads.erase(pads.begin()+ix);
  if(ground&&a.thru&&onPlane(a.p)){add(a);continue;}
  ++stamp;
  priority_queue<Step> q;
  auto push=[&](int p,int prev,int g){
   if(mark[p]==stamp&&g>=dist0[p])return;
   mark[p]=stamp;dist0[p]=g;pre[p]=prev;
   int h=ground?0:oct(p,a.p)+(a.thru||p/N==a.p/N?0:180);
   q.push({p,g,g+h*13/10});
  };
  if(ground){
   for(int p:n.tree)goal[p]=stamp;
   // A plated ground pad outside the plane can escape on any signal layer.
   if(a.thru){
    for(int l=0;l<3;l++){
     int p=a.p%N+l*N;
     if(ok(grid[p],n.id))push(p,-1,0);
    }
   }else push(a.p,-1,0);
  }else{
   if(a.thru)for(int l=0;l<3;l++)goal[a.p%N+l*N]=stamp;else goal[a.p]=stamp;
   for(int p:n.tree)push(p,-1,0);
  }
  int end=-1,best=INT_MAX;bool newvia=false;
  while(!q.empty()){
   auto [p,g,f]=q.top();q.pop();
   if(g!=dist0[p])continue;
   if(g>=best)break;
   if(goal[p]==stamp){end=p;newvia=false;break;}
   int last=pre[p]<0?0:p-pre[p];
   for(int j=0;j<8;j++){
    int u=p+dirs[j];Cell c=grid[u];
    if(!ok(c,n.id)||!contour::permitted(n.kind,p,j))continue;
    int w=(j%2?14:10)+(last&&last!=dirs[j]?24:0)+cost(c,penalty);
    if(p/N==1)w+=1;
    push(u,p,g+w);
   }
   int vp=p%N+3*N;
   if(ok(grid[vp],n.id)){
    int vc=g+cost(grid[vp],penalty*6)+(ground?260:470);
    if(ground){if(onPlane(p)&&vc<best){end=p;best=vc;newvia=true;}}
    else for(int u=p%N;u<3*N;u+=N)if(u!=p&&ok(grid[u],n.id))push(u,p,vc);
   }
  }
  if(end<0){conflict("unreachable",n.name,a.p,1,a.ref);cerr<<"unreachable "<<n.name<<" "<<a.ref<<"\n";return false;}
  vector<int> path;
  if(newvia)path.push_back(end%N+3*N);
  for(int p=end;p!=-1;p=pre[p]){
   path.push_back(p);
   if(pre[p]!=-1&&p/N!=pre[p]/N)path.push_back(p%N+3*N);
  }
  for(int p:path){
   n.painted.push_back(p);
   if(p/N==3)for(int l=0;l<3;l++)n.tree.push_back(p%N+l*N);else n.tree.push_back(p);
  }
  if(path.size()>1)n.paths.push_back(path);
  add(a);
 }
 return true;
}
void output(string file){
 ofstream out(file);
 for(auto &n:nets)for(auto &v:n.paths){
  out<<n.name<<" "<<int(radius[n.kind]*2000+.5);
  for(int i=0;i<int(v.size());i++){
   int p=v[i];if(i&&i+1<int(v.size())&&p/N!=3&&2*p==v[i-1]+v[i+1]&&p/N==v[i-1]/N)continue;
   out<<" "<<X(p)+originX<<" "<<Y(p)+originY<<" "<<p/N;
  }out<<"\n";
 }
}
int run(int argc,char**argv){
 if(argc!=3||!(cin>>leftEdge>>rightEdge>>topEdge>>bottomEdge))return 3;
    trialMode=string(argv[1])=="--trial";
    diagnostics=trialMode||getenv("PCB_ASSIST_DIAG");
    field::setup(leftEdge,rightEdge,topEdge,bottomEdge,14,4*(3*sizeof(Cell)+4*sizeof(int))+sizeof(int));
    for(auto &cells:map0)cells.resize(M);
    viaMask.resize(N);
    dist0.resize(M); pre.resize(M); goal.resize(M); mark.resize(M);
 int id,k,l,rect,special;double x,y,u,v,r;string cmd;
 RouteArea region;
    while(cin>>cmd){
        if(cmd=="priority"){
            int rank;
            if(nets.empty() || !(cin>>rank) || (rank!=-1 && rank!=1))return 3;
            nets.back().priority=rank;
            continue;
        }
        if(cmd=="area"){if(!region.read(cin))return 3;continue;}
  if(cmd=="ring"){if(!contour::read(cin))return 3;}
        else if(cmd=="plane" && (trialMode||string(argv[1])=="--escape")){
            if(!contour::read(cin))return 3;
            plane.push_back(move(contour::rings.back()));
            contour::rings.pop_back();
        }
        else if(cmd=="s"){cin>>id>>k>>l>>x>>y>>u>>v>>r>>rect>>special;
   if(!cin||k<0||k>2||l<0||l>3||!(r>=0&&r<=5)||!field::localize(x,y,u,v))return 3;
   shape(id,k,l,x,y,u,v,r,rect,special);}
  else if(cmd=="n"){Net n;cin>>n.id>>n.kind>>n.name;if(!cin||n.kind<0||n.kind>2||n.id<=0)return 3;nets.push_back(n);}
  else if(cmd=="p"){int i,j;string ref;cin>>i>>j>>l>>ref;if(!cin||nets.empty()||!field::anchor(i,j)||l<0||l>3)return 3;nets.back().pads.push_back({at(i,j,l%3),l==3,ref});}
  else return 3;
 }
 for(auto &n:nets)if(n.pads.empty())return 3;
 init();
    contour::apply({.30,.325,.30},.475,[](int k,int p,bool via){
        if(via)map0[k][p+3*N].stop=-1;
        else for(int l:{0,1,2})map0[k][p+l*N].stop=-1;
    });
    region.mask({radius[0],radius[1],radius[2]},.225,[](int k,int p,bool via){
        if(via)map0[k][p+3*N].stop=-1;
        else for(int l:{0,1,2})map0[k][p+l*N].stop=-1;
    });
    // Check nets independently. Never paint, negotiate or save copper.
    if(string(argv[1])=="--escape"){
        for(auto &n:nets){
            bool blocked=false;
            if(n.name=="GND")stable_partition(n.pads.begin(),n.pads.end(),
                [](Pad a){return a.thru && onPlane(a.p);});
            for(auto &a:n.pads)if(!ok(map0[n.kind][a.p],n.id)){
                cout<<n.name<<" "<<a.ref<<" blocked\n";
                blocked=true;
            }
            if(!blocked&&!route(n)){
                cout<<n.name;
                for(auto &a:n.pads)cout<<" "<<a.ref;
                cout<<"\n";
            }
        }
        return 0;
    }
    for(auto &n:nets)for(auto &a:n.pads)
        if(map0[n.kind][a.p].stop==-1){
            conflict("blocked",n.name,a.p,1,a.ref);
            cerr<<"Blocked pad anchor "<<a.ref<<" on "<<n.name<<"\n";
            return 2;
        }
    mt19937 rng(atoi(argv[2]));
 const int limit=trialMode?3:550;
 for(pass=0;pass<limit;pass++){
  penalty=min(500,10+pass*4);
  shuffle(nets.begin(),nets.end(),rng);
        if(any_of(nets.begin(),nets.end(),[](const Net& n){return n.priority!=0;})){
            stable_sort(nets.begin(),nets.end(),[](const Net& a,const Net& b){return a.priority<b.priority;});
            if(const char* path=getenv("PCB_ASSIST_ORDER")){
                ofstream log(path,ios::app);
                log<<pass;
                for(const Net& n:nets)if(!pass||n.score)log<<" "<<n.priority<<":"<<n.name;
                log<<"\n";
            }
        }
  for(auto &n:nets){
   if(pass&&n.score==0)continue;
   paint(n,-1);if(!route(n))return 2;paint(n,1);
  }
  // Raise historical cost at collisions, then rip up only conflicting nets.
  int tot=0,cnt=0;
  for(auto &n:nets){
   paint(n,-1);n.score=0;
   for(int p:n.painted)if(map0[n.kind][p].used){
    if(!n.score && pass+1==limit)conflict("congestion",n.name,p,1);
    n.score++;for(int j=0;j<3;j++)map0[j][p].hist+=p/N==3?280:45;for(int off:dirs)if(p+off<M)map0[n.kind][p+off].hist+=p/N==3?45:9;
   }
   tot+=n.score;cnt+=n.score>0;paint(n,1);
  }
  cerr<<pass<<" "<<tot<<" "<<cnt;
  if(cnt<=20)for(auto &n:nets)if(n.score)cerr<<" "<<n.name<<":"<<n.score;
  cerr<<"\n";
  // A viewer may sample complete passes. Never expose a half-written path file.
  if(!trialMode)if(const char *dest=getenv("PCB_ASSIST_FRAME")){
      string tmp=string(dest)+".part";
      output(tmp);
      if(rename(tmp.c_str(),dest)!=0)throw runtime_error("Cannot publish live paths");
  }
  if(!tot&&!trialMode)output(argv[1]);
  if(!tot)return 0;
 }
 return 1;
}

int main(int argc,char **argv){
    try { return run(argc,argv); }
    catch(const exception &error){
        cerr << "Grid: " << error.what() << "\n";
        return 3;
    }
}
