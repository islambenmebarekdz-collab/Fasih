// fasih-us-cli VOICE_DIR LABELS OUT.wav [s|q|e] [rate]
// LABELS: RHVoice full-context labels, one per line (times optional; the label is the last field)
#include "us_core.hpp"
#include "us_vocoder.hpp"
#include <fstream>
#include <iostream>
#include <sstream>
#include <chrono>
#include <cstdint>
#include <cmath>
#include <cstdio>
#include <cstdlib>
namespace fasih_us{extern std::vector<size_t>* debug_joins;}

static void write_wav(const std::string& path,const std::vector<float>& x,int sr)
{
  std::ofstream f(path,std::ios::binary);
  uint32_t n=x.size()*2;
  auto w32=[&](uint32_t v){f.write((char*)&v,4);};
  auto w16=[&](uint16_t v){f.write((char*)&v,2);};
  f.write("RIFF",4); w32(36+n); f.write("WAVEfmt ",8); w32(16); w16(1); w16(1); w32(sr); w32(sr*2); w16(2); w16(16);
  f.write("data",4); w32(n);
  for(float s: x){ long v=std::lround(s*32767.0); if(v>32767)v=32767; if(v<-32768)v=-32768; w16(uint16_t(int16_t(v))); }
}

int main(int argc,char** argv)
{
  if(argc<4){std::cerr<<"usage: fasih-us-cli VOICE LABELS OUT.wav [s|q|e]\n";return 1;}
  auto t0=std::chrono::steady_clock::now();
  fasih_us::voice v(argv[1]);
  auto t1=std::chrono::steady_clock::now();
  if(const char* dp=getenv("DUMPPH")){ int ph=std::atoi(dp); const auto& U=v.units(); for(size_t i=0;i<U.size();++i) if(U[i].phone==ph) { printf("%zu %d %u %llu %llu",i,U[i].half,U[i].utt,(unsigned long long)U[i].start,(unsigned long long)U[i].end); for(int k=0;k<v.jdim();++k) printf(" %.3f %.3f",fasih_us::half_to_float(U[i].jl[k]),fasih_us::half_to_float(U[i].jr[k])); printf(" %.3f\n",U[i].logdur); } return 0; }
  std::ifstream f(argv[2]); std::string l; std::vector<std::string> labs;
  while(std::getline(f,l)){ std::istringstream is(l); std::string tok,last; while(is>>tok) last=tok; if(!last.empty()) labs.push_back(last);}
  char ut=argc>4?argv[4][0]:'s';
  std::vector<float> out;
  {
    std::vector<fasih_us::target> T;
    for(size_t i=0;i<labs.size();++i){ fasih_us::target l,r; if(v.parse_label(labs[i],ut,l,r)){T.push_back(l);T.push_back(r);} else {l.phone=-1; l.pause_ms=(i==0)?30:(i+1==labs.size())?60:180; T.push_back(l);} }
    auto ts0=std::chrono::steady_clock::now();
    auto sel=fasih_us::select_units(v,T);
    auto ts1=std::chrono::steady_clock::now();
    std::cerr<<"select "<<std::chrono::duration<double>(ts1-ts0).count()*1000<<"ms\n";
    if(getenv("DIAG")) for(size_t k=0;k<T.size();++k){ if(sel.units[k]<0) continue; const auto& u=v.units()[sel.units[k]];
      fprintf(stderr,"%zu ph%d h%d dur %.0fms pred %.0fms f0 %.0f pred %.0f q %.2f utt %u at %.3f id %lld\n",k,T[k].phone,T[k].half,(u.end-u.start)/24.0,T[k].pred?std::exp(T[k].pdur)/24.0:0.0,(u.lf0l>0&&u.lf0r>0)?std::exp(0.5*(u.lf0l+u.lf0r)):0.0,T[k].pred?std::exp(T[k].plf0):0.0,u.quality/20.0,u.utt,(u.start-v.utt_start(u.utt))/24000.0,(long long)sel.units[k]);}
    int n=0,runs=0; int64_t prev=-2;
    for(auto id: sel.units){ if(id<0){prev=-2;continue;} ++n; if(id!=prev+1) ++runs; prev=id; }
    std::cerr<<"halves "<<n<<" runs "<<runs<<" avg run "<<(runs?double(n)/runs:0)<<" cost "<<sel.cost<<"\n";
    std::vector<size_t> J; fasih_us::debug_joins=&J;
    std::vector<size_t> jn;
    if(v.has_mel())
      {
        std::vector<float> frames; auto tm0=std::chrono::steady_clock::now();
        fasih_us::concatenate_mel(v,sel,frames,jn);
        auto vc=fasih_us::vocoder::shared(getenv("FASIH_ORT_LIB"),getenv("FASIH_VOCODER_DIR"));
        vc->process_mel(frames,jn,{},out);
        std::cerr<<"spectrum voice: "<<frames.size()/100<<" frames, "<<std::chrono::duration<double>(std::chrono::steady_clock::now()-tm0).count()*1000<<"ms\n";
      }
    else
    fasih_us::concatenate(v,sel,out,1.0,&jn);
    if(!v.has_mel())
    if(getenv("FASIH_VOCODER_DIR"))
      {
        auto vc=fasih_us::vocoder::shared(getenv("FASIH_ORT_LIB"),getenv("FASIH_VOCODER_DIR"));
        std::vector<float> y; auto tv0=std::chrono::steady_clock::now();
        if(getenv("NOSMOOTH")) jn.clear();
        vc->process(out,jn,{},y);
        std::cerr<<"vocoder "<<std::chrono::duration<double>(std::chrono::steady_clock::now()-tv0).count()*1000<<"ms\n";
        out.swap(y);
      }
    if(getenv("JOINS")){std::ofstream jf(std::string(argv[3])+".joins"); for(auto j: J) jf<<j<<"\n";}
  }
  auto t2=std::chrono::steady_clock::now();
  write_wav(argv[3],out,v.sample_rate());
  std::cerr<<"load "<<std::chrono::duration<double>(t1-t0).count()<<"s synth "<<std::chrono::duration<double>(t2-t1).count()*1000<<"ms audio "<<out.size()/double(v.sample_rate())<<"s\n";
}
