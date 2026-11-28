#pragma once
#include <array>
#include <set>
#include <sstream>

namespace lineup {
static const std::wstring names_bank=L"audiodata/speechdata/por_br/lineup_names.sbs";
static const std::wstring players_bank=L"audiodata/speechdata/por_br/lineup_players.sbs";
struct Player {DWORD id=0,role=0;};
struct Roster {uintptr_t registry=0,scene=0,team=0;DWORD club=0;std::array<Player,11> players{};};
static bool roster(Roster& result){
 const auto image=reinterpret_cast<uintptr_t>(GetModuleHandleW(nullptr));
 auto get=[](uintptr_t at,auto& value){return at>=0x10000&&read_memory(reinterpret_cast<void*>(at),&value,sizeof(value));};
 uintptr_t manager=0,world=0,game=0,registry=0,scene=0;DWORD phase=99;BYTE replay=1;
 auto owned=[&](uintptr_t at,uintptr_t rva){uintptr_t value=0;return get(at,value)&&value==image+rva;};
 if(!get(image+0x3517c10,scene)||!owned(scene,0x20ff390)||!owned(image+0x20ff390+0x30,0x39fee10)||!owned(image+0x20ff390+0x70,0x3a00d60)||!get(scene+0x3c,phase)||phase>32||!get(scene+0x39,replay)||replay)return false;
 if(!get(image+0x3517420,manager)||!owned(manager,0x2226730)||!get(manager+8,world)||!owned(world,0x2225d90)||!get(world+0x10,game)||!owned(game,0x2309370)||!get(game+0x20,registry))return false;
 auto collection=[&](DWORD slot,DWORD minimum,DWORD maximum,std::vector<uintptr_t>& objects){
  const auto at=registry+8+slot*32;DWORD kind=0,count=0;uintptr_t pairs=0;
  if(!get(at,kind)||kind!=slot||!get(at+16,count)||count<minimum||count>maximum||!get(at+24,pairs)||pairs<0x10000)return false;
  for(DWORD i=0;i<count;++i){uintptr_t object=0;if(!get(pairs+i*16+8,object))return false;objects.push_back(object);}return true;
 };
 std::vector<uintptr_t> teams,players;if(!collection(15,2,2,teams)||!collection(12,22,128,players))return false;
 unsigned matches=0;DWORD side=99;uintptr_t team=0;
 for(auto t:teams){DWORD club=0,s=99;uintptr_t stats=0,reg=0;
  if(!owned(t,0x22fe9f0)||!get(t+0x30,reg)||reg!=registry||!get(t+0x58,s)||s>1||!get(t+0x50,stats)||!get(stats+0x80,club))return false;
  if(club==1043){team=t;side=s;++matches;}
 }
 if(matches!=1)return false;std::vector<Player> starting;std::set<DWORD> ids;
 for(auto p:players){uintptr_t reg=0,info=0,boundTeam=0;int fields[5]{};
  if(!owned(p,0x22fe740)||!get(p+0x38,reg)||reg!=registry||!get(p+0xa0,info)||!read_memory(reinterpret_cast<void*>(info),fields,sizeof(fields)))return false;
  if(fields[3]!=static_cast<int>(side))continue;
  if(fields[2]!=1043||fields[1]<=0||fields[1]>10000000||fields[4]<0||fields[4]>32||!get(p+0x88,boundTeam)||boundTeam!=team)return false;
  if(fields[4]<28){if(!ids.insert(static_cast<DWORD>(fields[1])).second)return false;starting.push_back({static_cast<DWORD>(fields[1]),static_cast<DWORD>(fields[4])});}
 }
 if(starting.size()!=11)return false;
 uintptr_t check=0;if(!get(image+0x3517420,check)||check!=manager||!get(game+0x20,check)||check!=registry||!get(image+0x3517c10,check)||check!=scene)return false;
 std::sort(starting.begin(),starting.end(),[](const Player& a,const Player& b){return a.role<b.role||(a.role==b.role&&a.id<b.id);});
 result.registry=registry;result.scene=scene;result.team=team;result.club=1043;std::copy(starting.begin(),starting.end(),result.players.begin());return true;
}
static DWORD be32(const BYTE* p){return DWORD(p[0])<<24|DWORD(p[1])<<16|DWORD(p[2])<<8|p[3];}
static void set_be32(BYTE* p,DWORD v){p[0]=BYTE(v>>24);p[1]=BYTE(v>>16);p[2]=BYTE(v>>8);p[3]=BYTE(v);}
static DWORD samples(const AudioAsset& a){return a&&a->size()>=12?be32(a->data()+8)&0x1fffffff:0;}
// EA Speex uses 640-sample frames and one 509-sample decoder delay per stream.
// Preserve every encoded packet, declaring padding and subsequent delays as
// normal samples so no trailing player name is truncated at a join.
static AudioAsset join(const std::vector<AudioAsset>& parts){
 if(parts.empty()||parts.size()>16)return {};auto owner=std::make_shared<MappedPackage>();auto& out=owner->generated;DWORD total=0;bool first=true;
 for(std::size_t index=0;index<parts.size();++index){
  const auto& a=parts[index];if(!a||a->size()<16||a->data()[0]!=0x48||be32(a->data())!=0x4800000c||be32(a->data()+4)!=0x19007d00)return {};
  struct Chunk {std::size_t at,size;DWORD frames;};std::vector<Chunk> chunks;DWORD frames=0;std::size_t at=12;
  while(at+4<=a->size()&&a->data()[at]==0x44){
   const auto n=be32(a->data()+at)&0xffffff;if(n<9||n>a->size()-at)return {};std::size_t p=at+8;DWORD count=0;
   while(p<at+n){const auto size=a->data()[p];if(!size||size>at+n-p-1)return {};p+=1+size;++count;}
   if(p!=at+n)return {};chunks.push_back({at,n,count});frames+=count;at+=n;
  }
  if(at+4>a->size()||a->data()[at]!=0x45||!frames)return {};
  const auto end=be32(a->data()+at)&0xffffff;if(end<4||end>7||at+end!=a->size())return {};
  for(auto padding=at+4;padding<a->size();++padding)if(a->data()[padding])return {};
  const auto n=samples(a);if(frames*640<509+n||frames*640-509-n>=640)return {};const auto tail=frames*640-509-n;
  if(out.empty())out.insert(out.end(),a->data(),a->data()+12);
  for(std::size_t c=0;c<chunks.size();++c){
   const auto& chunk=chunks[c];const auto offset=out.size();out.insert(out.end(),a->data()+chunk.at,a->data()+chunk.at+chunk.size);
   DWORD count=chunk.frames*640;
   if(first){if(count<509)return {};count-=509;first=false;}
   if(index+1==parts.size()&&c+1==chunks.size()){if(count<tail)return {};count-=tail;}
   set_be32(out.data()+offset+4,count);total+=count;
  }
 }
 if(total>32000*45)return {};set_be32(out.data()+8,0x40000000|total);const BYTE end[]={0x45,0,0,4};out.insert(out.end(),end,end+4);
 owner->data=out.data();owner->size=out.size();return std::make_shared<AudioView>(AudioView{owner,owner->data,owner->size});
}
static AudioAsset make(const std::shared_ptr<Profile>& profile,const Roster& team,const AudioAsset& intro,unsigned long long sequence,int& error){
 if(team.club!=1043){error=5;return {};}std::set<DWORD> unique;
 for(const auto& p:team.players)if(!p.id||p.role>=28||!unique.insert(p.id).second){error=6;return {};}
 std::vector<AudioAsset> parts{intro};DWORD total=samples(intro);
 for(const auto& p:team.players){auto namecall=sample(profile,names_bank,p.id);if(!namecall){error=2;return {};}auto a=namecall->variants.front();parts.push_back(a);total+=samples(a);}
 if(total>32000*32){error=3;return {};}
 // All eleven names come first in the plan. Add complete, player-specific
 // descriptions only while the full team introduction remains under 32 s.
 for(unsigned step=0;step<11;++step){const auto i=(step+static_cast<unsigned>(sequence))%11;auto description=sample(profile,players_bank,team.players[i].id);if(!description)continue;
  const auto a=description->variants[(sequence+i)%description->variants.size()];const auto base=samples(parts[i+1]),extra=samples(a);
  if(extra>=base&&total+extra-base<=32000*30){parts[i+1]=a;total+=extra-base;}
 }
 auto result=join(parts);error=result?0:4;return result;
}
struct State {std::mutex mutex;unsigned long long triggers=0,composed=0,failures=0,sequence=0;int error=0;std::array<DWORD,11> last{};std::map<std::wstring,AudioAsset> cache;};
static State state;
static AudioAsset select(const std::shared_ptr<Profile>& profile,const std::wstring& bank,uint64_t offset,const AudioAsset& intro){
 auto name=bank.substr(bank.find_last_of(L'/')+1);auto marker=L"audiodata/speechdata/por_br/lineup_trigger_"+name;
 if(!sample(profile,marker,offset))return {};
 std::lock_guard<std::mutex> lock(state.mutex);++state.triggers;Roster team;
 if(!roster(team)){++state.failures;state.error=1;return {};}
 std::wostringstream token;token<<team.registry<<L'|'<<team.scene<<L'|'<<team.team<<L'|'<<g_shared->command<<L'|'<<profile.get();
 for(const auto& p:team.players)token<<L'|'<<p.id;
 auto cached=state.cache.find(token.str());if(cached!=state.cache.end())return cached->second;
 auto result=make(profile,team,intro,state.sequence,state.error);if(!result){++state.failures;return {};}
 for(unsigned i=0;i<11;++i)state.last[i]=team.players[i].id;
 state.cache.emplace(token.str(),result);++state.composed;++state.sequence;state.error=0;return result;
}
static void diagnostic(const wchar_t* root){
 static unsigned long long prior=~0ull;std::lock_guard<std::mutex> lock(state.mutex);
 const auto command=g_shared?g_shared->command:0;const auto revision=state.triggers+(static_cast<unsigned long long>(command)<<32);
 if(prior==revision)return;prior=revision;auto profile=current();const bool assets=profile&&bool(sample(profile,names_bank,233605));
 wchar_t path[32768]{};swprintf_s(path,L"%s\\ModCarrerMode\\runtime\\lineup_narration_status.json",root);FILE* f=nullptr;
 if(!_wfopen_s(&f,path,L"wb")){
  fprintf(f,"{\"revision\":1,\"pid\":%lu,\"assets_ready\":%s,\"triggers\":%llu,\"composed\":%llu,\"failures\":%llu,\"error\":%d,\"players\":[",GetCurrentProcessId(),assets?"true":"false",state.triggers,state.composed,state.failures,state.error);
  for(unsigned i=0;i<11;++i)fprintf(f,"%s%lu",i?",":"",state.last[i]);fprintf(f,"]}\n");fclose(f);
 }
}
}
