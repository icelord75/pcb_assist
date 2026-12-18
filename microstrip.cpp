// Odd-mode quasi-static estimate for a symmetric coated microstrip pair.
// Micrometres. Solve div(epsilon grad V)=0 on half the section, then use
// stored field energy to estimate odd capacitance in air and dielectric.
#include <algorithm>
#include <cmath>
#include <iostream>
#include <vector>
using namespace std;
int main(int argc,char**argv){
 if(argc!=10){cerr<<"width gap substrate copper mask Dk Dk_mask grid domain_um\n";return 1;}
 double w=stod(argv[1]),s=stod(argv[2]),h=stod(argv[3]),t=stod(argv[4]),m=stod(argv[5]);
 double er=stod(argv[6]),em=stod(argv[7]),d=stod(argv[8]),box=stod(argv[9]);
 if(min({w,s,h,t,d,box})<=0||m<0||er<1||em<1||s/2+w+m>=box||h+t+m>=box||box/d>2000)return 2;
 int n=lround(box/d)+1;
 auto strip=[&](double x,double y){return x>=s/2&&x<=s/2+w&&y>=h&&y<=h+t;};
 auto cap=[&](bool air){
  vector<double> v(n*n),a(n*n),b(n*n);
  auto eps=[&](double x,double y){
   if(air)return 1.;
   if(y<h)return er;
   if(y<h+m||(x>=s/2-m&&x<=s/2+w+m&&y<h+t+m))return em;
   return 1.;
  };
  vector<int> update;
  for(int j=0;j<n;j++)for(int i=0;i<n;i++){
   double x=i*d,y=j*d;int p=i+n*j;
   a[p]=(eps(x+d/2,y+d/2)+eps(x+d/2,y-d/2))/2;
   b[p]=(eps(x+d/2,y+d/2)+eps(x-d/2,y+d/2))/2;
   if(strip(x,y))v[p]=1;
   else if(i&&j&&i<n-1&&j<n-1)update.push_back(p);
  }
  double omega=2./(1+sin(3.14159265/n));
  for(int it=0;it<20*n;it++){
   double err=0;
   for(int p:update){
    double val=(v[p-1]*a[p-1]+v[p+1]*a[p]+v[p-n]*b[p-n]+v[p+n]*b[p])/(a[p]+a[p-1]+b[p]+b[p-n]);
    err=max(err,abs(val-v[p]));v[p]+=omega*(val-v[p]);
   }
   if(err<1e-8)break;
   if(it==20*n-1)throw runtime_error("no convergence");
  }
  double energy=0;
  for(int j=0;j<n-1;j++)for(int i=0;i<n-1;i++){
   int p=i+n*j;
   energy+=a[p]*pow(v[p]-v[p+1],2)+b[p]*pow(v[p]-v[p+n],2);
  }
  return energy;
 };
 cout<<2*376.730313668/sqrt(cap(true)*cap(false))<<" ohm\n";
}
