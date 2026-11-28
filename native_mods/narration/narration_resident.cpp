#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <vector>
#include <string>
#include <map>
#include <memory>
#include <mutex>
#include <algorithm>
#include <cstdio>
#include <cstdint>
#include <cwctype>
#include <atomic>

struct Shared {
    DWORD version, owner, heartbeat, command, ack, ready, phase, status, error;
    DWORD reads, replaced, cache_count, cache_writes, unsupported;
    wchar_t package[1024];
};
struct MusicShared {
    DWORD version, owner, heartbeat, command, ack, ready, phase, status, error;
    DWORD reads, replaced, hook_calls, description_reads, sbs_paths, music_paths;
    wchar_t last_path[256];
    wchar_t package[1024];
};
// Keep complete SPS files addressable for the decoder without copying a full
// narration twice into RAM. Views remain owned for the game's lifetime.
struct MappedPackage {
    HANDLE file=INVALID_HANDLE_VALUE,mapping=nullptr;
    const BYTE *data=nullptr;size_t size=0;
    ~MappedPackage(){if(data&&mapping)UnmapViewOfFile(data);if(mapping)CloseHandle(mapping);if(file!=INVALID_HANDLE_VALUE)CloseHandle(file);}
};
struct AudioView {
    std::shared_ptr<MappedPackage> owner;const BYTE *pointer;size_t length;
    const BYTE *data()const{return pointer;}
    size_t size()const{return length;}
    BYTE operator[](size_t index)const{return pointer[index];}
};
using AudioAsset=std::shared_ptr<AudioView>;
struct AudioChoice {
    std::vector<AudioAsset> variants;volatile LONG sequence=-1;
    AudioAsset next(){return variants[static_cast<DWORD>(InterlockedIncrement(&sequence))%variants.size()];}
    const BYTE *data()const{return variants.front()->data();}
    size_t size()const{return variants.front()->size();}
};
using AudioSlot=std::shared_ptr<AudioChoice>;
struct Profile {
    std::map<std::wstring,std::map<uint64_t,AudioSlot>> banks;
    std::vector<std::shared_ptr<Profile>> layers;
    bool empty()const{return banks.empty()&&layers.empty();}
};
static AudioSlot sample(const std::shared_ptr<Profile>& profile,const std::wstring& bank,uint64_t offset){
    if(!profile)return {};
    auto b=profile->banks.find(bank);if(b!=profile->banks.end()){auto a=b->second.find(offset);if(a!=b->second.end())return a->second;}
    for(auto i=profile->layers.rbegin();i!=profile->layers.rend();++i){auto a=sample(*i,bank,offset);if(a)return a;}
    return {};
}
// Opt-in policy carried by the AI package. An empty/original profile never
// acquires this policy, and music remains on its independent channel.
static const std::wstring ai_policy_bank=L"audiodata/speechdata/por_br/ia_only_policy.sbs";
static AudioAsset select_speech(const std::shared_ptr<Profile>& profile,const std::wstring& bank,uint64_t offset,bool& muted){
    muted=false;if(bank.rfind(L"audiodata/speechdata/por_br/",0)!=0)return {};
    auto chosen=sample(profile,bank,offset);if(chosen)return chosen->next();
    auto policy=sample(profile,ai_policy_bank,0);if(!policy)return {};
    muted=true;return policy->variants.front();
}
static Shared *g_shared;
static MusicShared *g_music_shared;
static std::shared_ptr<Profile> g_profile;
static std::shared_ptr<Profile> g_music_profile;
static std::map<std::wstring,std::shared_ptr<Profile>> g_packages;
static std::mutex g_mutex;
static FILE *g_log;
static SRWLOCK g_lifecycle = SRWLOCK_INIT;
static HANDLE g_worker;
static HANDLE g_stop_event;
static volatile LONG g_stopping;
static bool g_hook_installed;
using Playback=void *(__fastcall *)(void *,void *,void *,void *,DWORD,float,BYTE);
static Playback original_playback;
static std::atomic<unsigned long long> g_speech_until{0};
extern "C" __declspec(dllexport) BOOL WINAPI Fifa16NarrationSpeechBusy(){return GetTickCount64()<g_speech_until.load()?TRUE:FALSE;}
static void speech_duration(const AudioAsset& sound){
    if(!sound || sound->size()<12)return;
    const BYTE* h=sound->data();if(h[0]!=0x48)return;
    const unsigned rate=(unsigned(h[6])<<8)|h[7];
    const unsigned count=((unsigned(h[8])<<24)|(unsigned(h[9])<<16)|(unsigned(h[10])<<8)|h[11])&0x1fffffff;
    if(rate<8000||rate>192000)return;
    const auto until=GetTickCount64()+std::min<unsigned long long>(90000,1000ull*count/rate);
    auto previous=g_speech_until.load();while(previous<until&&!g_speech_until.compare_exchange_weak(previous,until)){}
}
static bool stopping(){return InterlockedCompareExchange(&g_stopping,0,0)!=0;}
static bool alive(){return !stopping() && g_shared && g_shared->owner && GetTickCount()-g_shared->heartbeat<5000;}
static bool music_alive(){return !stopping() && g_music_shared && g_music_shared->owner && GetTickCount()-g_music_shared->heartbeat<5000;}
static std::wstring lower(std::wstring s){std::transform(s.begin(),s.end(),s.begin(),towlower);return s;}
static void log_line(const char *s){if(g_log){fprintf(g_log,"%lu %s\n",GetTickCount(),s);fflush(g_log);}}
static std::shared_ptr<Profile> current(){std::lock_guard<std::mutex> lock(g_mutex);return g_profile;}
static std::shared_ptr<Profile> current_music(){std::lock_guard<std::mutex> lock(g_mutex);return g_music_profile;}
static bool read_memory(const void *address,void *dest,size_t size){SIZE_T got=0;return ReadProcessMemory(GetCurrentProcess(),address,dest,size,&got) && got==size;}
static std::wstring bank_path(const void *address){
    char bytes[512];size_t length=0;
    for(;length<sizeof(bytes)-1;++length){if(!read_memory((const BYTE *)address+length,bytes+length,1))return L"";if(!bytes[length])break;}
    if(length==sizeof(bytes)-1)return L"";
    std::wstring path;
    for(size_t i=0;i<length;++i){unsigned char c=bytes[i];if(c>=128 || (c && (c<32 || c>126)))return L"";path+=c=='\\'?L'/':wchar_t(c);}
    path=lower(path);
    auto speech=path.find(L"audiodata/speechdata/por_br/");
    auto music=path.find(L"audiodata/sfx/intromusic_");
    if(speech!=std::wstring::npos || music!=std::wstring::npos){
        auto pos=speech==std::wstring::npos?music:music==std::wstring::npos?speech:std::min(speech,music);
        return path.substr(pos);
    }
    return path;
}
#include "lineup_individual_trace.h"
static void *__fastcall redirected_playback(void *description,void *arg2,void *arg3,void *player,DWORD arg5,float arg6,BYTE arg7){
    if(music_alive())InterlockedIncrement((LONG *)&g_music_shared->hook_calls);
    BYTE copy[80];
    if(read_memory(description,copy,sizeof(copy))){
        const void *path=nullptr;uint64_t offset=0;memcpy(&path,copy+0x30,8);memcpy(&offset,copy+8,8);
        auto key=bank_path(path);
        if(music_alive()){
            InterlockedIncrement((LONG *)&g_music_shared->description_reads);
            if(key.find(L".sbs")!=std::wstring::npos)InterlockedIncrement((LONG *)&g_music_shared->sbs_paths);
            if(key.find(L"intromusic")!=std::wstring::npos){
                InterlockedIncrement((LONG *)&g_music_shared->music_paths);
                size_t n=std::min<size_t>(key.size(),255);
                for(size_t i=0;i<n;++i)g_music_shared->last_path[i]=key[i];
                g_music_shared->last_path[n]=0;
            }
        }
        if(key.rfind(L"audiodata/sfx/intromusic_",0)==0){
            auto profile=current_music();
            if(music_alive() && profile){
                auto chosen=sample(profile,key,offset);
                if(chosen){
                    InterlockedIncrement((LONG *)&g_music_shared->reads);
                    {
                        const void *resident=chosen->next()->data();uint64_t zero=0;
                        memcpy(copy+0x18,&resident,8);memcpy(copy+8,&zero,8);memcpy(copy+0x30,&zero,8);copy[0x44]=1;
                        InterlockedIncrement((LONG *)&g_music_shared->replaced);
                        return original_playback(copy,arg2,arg3,player,arg5,arg6,arg7);
                    }
                }
            }
        }else if(key.rfind(L"audiodata/speechdata/por_br/",0)==0){
            auto profile=current();
            if((alive() || sample(profile,ai_policy_bank,0)) && profile && !profile->empty()){
                bool muted=false;auto selected=select_speech(profile,key,offset,muted);
                if(selected){
                    if(alive()){InterlockedIncrement((LONG *)&g_shared->reads);if(muted)InterlockedIncrement((LONG *)&g_shared->unsupported);}
                    {
                        individual_trace::observe(key,offset);
                        const void *resident=selected->data();uint64_t zero=0;
                        speech_duration(selected);
                        // The resident SPS header carries the replacement's full duration.
                        memcpy(copy+0x18,&resident,8);memcpy(copy+8,&zero,8);memcpy(copy+0x30,&zero,8);copy[0x44]=1;
                        if(alive())InterlockedIncrement((LONG *)&g_shared->replaced);
                        return original_playback(copy,arg2,arg3,player,arg5,arg6,arg7);
                    }
                }
            }
        }
    }
    return original_playback(description,arg2,arg3,player,arg5,arg6,arg7);
}
static bool install_playback_hook(){
    BYTE *module=(BYTE *)GetModuleHandleW(nullptr),*site=module+0x3c866c1,*target=module+0x3c30c90;
    const BYTE expected_call[]={0xe8,0xca,0xa5,0xfa,0xff};
    const BYTE expected_target[]={0x53,0x48,0x83,0xec,0x20,0x48,0x83,0x79,0x18,0,0x4c,0x89,0xcb,0x75,0x44};
    // Both signatures were verified in live FIFA16 RAM. Other builds are
    // refused before modifying executable code.
    BYTE call_bytes[5],target_bytes[sizeof(expected_target)];
    if(!read_memory(site,call_bytes,5) || !read_memory(target,target_bytes,sizeof(target_bytes)) || memcmp(call_bytes,expected_call,5) || memcmp(target_bytes,expected_target,sizeof(target_bytes)))return false;
    BYTE *relay=nullptr;uintptr_t origin=(uintptr_t)site&~uintptr_t(65535);
    for(uintptr_t distance=65536;distance<0x70000000 && !relay;distance+=65536){
        for(int direction:{1,-1}){
            if(direction<0 && distance>origin)continue;
            uintptr_t candidate=direction>0?origin+distance:origin-distance;
            relay=(BYTE *)VirtualAlloc((void *)candidate,4096,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);if(relay)break;
        }
    }
    if(!relay)return false;
    BYTE jump[]={0xff,0x25,0,0,0,0};memcpy(relay,jump,6);void *destination=(void *)redirected_playback;memcpy(relay+6,&destination,8);
    DWORD old=0,ignored=0;
    if(!VirtualProtect(relay,4096,PAGE_EXECUTE_READ,&old)){VirtualFree(relay,0,MEM_RELEASE);return false;}
    FlushInstructionCache(GetCurrentProcess(),relay,14);original_playback=(Playback)target;
    BYTE call[5]={0xe8};int32_t displacement=(int32_t)(relay-(site+5));memcpy(call+1,&displacement,4);
    if(!VirtualProtect(site,5,PAGE_EXECUTE_READWRITE,&old)){VirtualFree(relay,0,MEM_RELEASE);return false;}
    memcpy(site,call,5);FlushInstructionCache(GetCurrentProcess(),site,5);VirtualProtect(site,5,old,&ignored);return true;
}
struct Reader{
    std::shared_ptr<MappedPackage> package;size_t pos=0;
    template<class T>T get(){if(pos>package->size || sizeof(T)>package->size-pos)throw 1;T value;memcpy(&value,package->data+pos,sizeof(T));pos+=sizeof(T);return value;}
    AudioAsset bytes(DWORD size){if(size>64*1024*1024 || pos>package->size || size>package->size-pos)throw 1;auto value=std::make_shared<AudioView>(AudioView{package,package->data+pos,size});pos+=size;return value;}
    std::wstring path(){DWORD size=get<DWORD>();if(size>1024)throw 1;auto value=bytes(size*2);return std::wstring((const wchar_t *)value->data(),size);}
};
static std::shared_ptr<Profile> load(const wchar_t *path,bool music=false,unsigned depth=0){
    if(depth>4)throw 13;
    WIN32_FILE_ATTRIBUTE_DATA attributes={};
    if(!GetFileAttributesExW(path,GetFileExInfoStandard,&attributes))throw 2;
    const uint64_t file_size=(uint64_t(attributes.nFileSizeHigh)<<32)|attributes.nFileSizeLow;
    auto key=(music?L"music|":L"speech|")+lower(path)+L"|"+std::to_wstring(attributes.ftLastWriteTime.dwHighDateTime)+L"|"+std::to_wstring(attributes.ftLastWriteTime.dwLowDateTime)+L"|"+std::to_wstring(file_size);
    auto cached=g_packages.find(key);if(cached!=g_packages.end())return cached->second;
    if(file_size<12 || file_size>4ull*1024*1024*1024)throw 3;
    auto mapped=std::make_shared<MappedPackage>();
    mapped->file=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(mapped->file==INVALID_HANDLE_VALUE)throw 2;
    LARGE_INTEGER actual{};if(!GetFileSizeEx(mapped->file,&actual) || uint64_t(actual.QuadPart)!=file_size)throw 4;
    mapped->mapping=CreateFileMappingW(mapped->file,nullptr,PAGE_READONLY,0,0,nullptr);if(!mapped->mapping)throw 4;
    mapped->data=static_cast<const BYTE *>(MapViewOfFile(mapped->mapping,FILE_MAP_READ,0,0,0));if(!mapped->data)throw 4;
    mapped->size=static_cast<size_t>(file_size);Reader r;r.package=mapped;
    auto magic=r.get<uint64_t>();
    if(magic==0x00314d504e363146ull){ // F16NPM1: immutable base plus small overlays
        if(music)throw 5;auto profile=std::make_shared<Profile>();DWORD count=r.get<DWORD>();if(!count||count>16)throw 6;
        for(DWORD i=0;i<count;++i){auto part=r.path();if(part.empty())throw 7;profile->layers.push_back(load(part.c_str(),false,depth+1));}
        if(r.pos!=mapped->size)throw 11;g_packages[key]=profile;return profile;
    }
    bool variants=magic==0x00344b504e363146ull;
    bool pooled=variants||magic==0x00334b504e363146ull;
    if(!pooled && magic!=0x00324b504e363146ull)throw 5; // F16NPK2/3/4
    auto validate=[](const AudioView& bytes) {
        if(bytes.size()<12 || bytes[0]!=0x48)throw 9;
        size_t pos=0;bool ended=false;
        while(pos+4<=bytes.size()){
            DWORD block=(DWORD(bytes[pos])<<24)|(DWORD(bytes[pos+1])<<16)|(DWORD(bytes[pos+2])<<8)|bytes[pos+3];
            DWORD length=block&0xffffff;BYTE type=block>>24;
            if(type==0x45){length=std::max<DWORD>(4,length);ended=pos+length==bytes.size();break;}
            if(length<4 || length>bytes.size()-pos)throw 9;pos+=length;
        }
        if(!ended)throw 9;
    };
    std::vector<AudioAsset> pool;
    if(pooled){
        DWORD count=r.get<DWORD>();if(count>100000)throw 6;pool.reserve(count);
        for(DWORD i=0;i<count;++i){auto bytes=r.bytes(r.get<DWORD>());validate(*bytes);pool.push_back(std::move(bytes));}
    }
    DWORD count=r.get<DWORD>();if(count>64)throw 6;auto profile=std::make_shared<Profile>();
    for(DWORD i=0;i<count;++i){
        auto bank=lower(r.path());
        if(music){
            if(bank.rfind(L"audiodata/sfx/intromusic_",0)!=0 || bank.find(L"..")!=std::wstring::npos || bank.find(L".sbs")==std::wstring::npos)throw 7;
        }else if(bank.rfind(L"audiodata/speechdata/por_br/",0)!=0)throw 7;
        DWORD samples=r.get<DWORD>();if(samples>100000 || profile->banks.count(bank))throw 8;auto &assets=profile->banks[bank];
        for(DWORD j=0;j<samples;++j){
            uint64_t offset=r.get<uint64_t>();if(assets.count(offset))throw 9;
            auto choice=std::make_shared<AudioChoice>();
            if(pooled){DWORD choices=variants?r.get<DWORD>():1;if(!choices||choices>4096)throw 9;for(DWORD k=0;k<choices;++k){DWORD index=r.get<DWORD>();if(index>=pool.size())throw 9;choice->variants.push_back(pool[index]);}}
            else {auto bytes=r.bytes(r.get<DWORD>());validate(*bytes);choice->variants.push_back(std::move(bytes));}
            assets.emplace(offset,std::move(choice));
        }
    }
    if(r.pos!=mapped->size)throw 11;g_packages[key]=profile;return profile;
}
static DWORD WINAPI worker(void *stop_event){
    wchar_t root[32768]{};
    const DWORD length=GetModuleFileNameW(nullptr,root,_countof(root));
    if(length && length<_countof(root)){
        if(auto slash=wcsrchr(root,L'\\')){
            slash[1]=0;
            _wfopen_s(&g_log,(std::wstring(root)+L"ModCarrerMode\\logs\\narration_redirect.log").c_str(),L"a");
        }
    }
    // The game-owned mod host can load us before FIFA has finished unpacking.
    // Wait for a live Server pre-match session and retain both byte signatures.
    DWORD next_install=GetTickCount();
    log_line("Narration module loaded; waiting for the pre-match Server channel");
    DWORD observed_owner=0,observed_music_owner=0;
    while(!stopping()){
        if(!g_shared){HANDLE map=OpenFileMappingW(FILE_MAP_ALL_ACCESS,FALSE,L"Local\\FIFA16_Narration_v1");if(map){g_shared=(Shared *)MapViewOfFile(map,FILE_MAP_ALL_ACCESS,0,0,sizeof(Shared));CloseHandle(map);}}
        if(!g_music_shared){HANDLE map=OpenFileMappingW(FILE_MAP_ALL_ACCESS,FALSE,L"Local\\FIFA16_IntroMusic_v1");if(map){g_music_shared=(MusicShared *)MapViewOfFile(map,FILE_MAP_ALL_ACCESS,0,0,sizeof(MusicShared));CloseHandle(map);}}
        if(!g_hook_installed && ((alive() && g_shared->version==1 && g_shared->phase==1) || (music_alive() && g_music_shared->version==1 && g_music_shared->phase==1)) &&
           (LONG)(GetTickCount()-next_install)>=0){
            g_hook_installed=install_playback_hook();next_install=GetTickCount()+5000;
            log_line(g_hook_installed?"Resident speech playback hook installed":"FIFA build signatures unavailable; no hook installed");
        }
        if(g_shared && g_shared->version==1){
            g_shared->ready=g_hook_installed?1:0;
            if(!alive() || observed_owner!=g_shared->owner){std::lock_guard<std::mutex> lock(g_mutex);if(!sample(g_profile,ai_policy_bank,0))g_profile.reset();observed_owner=g_shared->owner;}
            if(g_hook_installed && alive() && g_shared->command!=g_shared->ack){DWORD command=g_shared->command;g_shared->status=1;g_shared->error=0;
                try{
                    if(g_shared->phase!=1)throw 12;auto profile=load(g_shared->package);
                    if(g_shared->phase!=1 || !alive() || command!=g_shared->command)throw 12;
                    {std::lock_guard<std::mutex> lock(g_mutex);
                        // The resident decoder retains raw SPS pointers. Keep
                        // selected assets alive for the game's lifetime.
                        g_profile=profile;
                    }
                    g_shared->status=2;log_line("Narration selected; full resident SPS assets active");
                }catch(int error){g_shared->error=error;g_shared->status=3;log_line("Narration profile rejected");}
                 catch(...){g_shared->error=20;g_shared->status=3;log_line("Narration load failed");}
                g_shared->ack=command;
            }
        }
        if(g_music_shared && g_music_shared->version==1){
            g_music_shared->ready=g_hook_installed?1:0;
            if(!music_alive() || observed_music_owner!=g_music_shared->owner){
                std::lock_guard<std::mutex> lock(g_mutex);g_music_profile.reset();observed_music_owner=g_music_shared->owner;
            }
            if(g_hook_installed && music_alive() && g_music_shared->command!=g_music_shared->ack){
                DWORD command=g_music_shared->command;g_music_shared->status=1;g_music_shared->error=0;
                try{
                    if(g_music_shared->phase!=1)throw 12;
                    if(!g_music_shared->package[0]){
                        {std::lock_guard<std::mutex> lock(g_mutex);g_music_profile.reset();}
                        g_music_shared->status=2;log_line("Intro music cleared; original game banks active");
                    }else{
                        auto profile=load(g_music_shared->package,true);
                        if(g_music_shared->phase!=1 || !music_alive() || command!=g_music_shared->command)throw 12;
                        if(profile->banks.empty())throw 9;
                        {std::lock_guard<std::mutex> lock(g_mutex);g_music_profile=profile;}
                        g_music_shared->status=2;log_line("Intro music profile loaded; playback redirection must be confirmed by counters");
                    }
                }catch(int error){g_music_shared->error=error;g_music_shared->status=3;log_line("Intro music profile rejected");}
                 catch(...){g_music_shared->error=20;g_music_shared->status=3;log_line("Intro music profile load failed");}
                g_music_shared->ack=command;
            }
        }
        individual_trace::flush(root);
        if(WaitForSingleObject(stop_event,50)!=WAIT_TIMEOUT)break;
    }
    if(g_shared && g_shared->version==1)g_shared->ready=0;
    if(g_music_shared && g_music_shared->version==1)g_music_shared->ready=0;
    if(g_log){fclose(g_log);g_log=nullptr;}
    return 0;
}

extern "C" __declspec(dllexport) unsigned WINAPI Fifa16ModGetApiVersion(){return 1;}

extern "C" __declspec(dllexport) BOOL WINAPI Fifa16ModStart(const char*){
    AcquireSRWLockExclusive(&g_lifecycle);
    if(!g_worker){
        HANDLE stop_event=CreateEventW(nullptr,TRUE,FALSE,nullptr);
        HMODULE pinned=nullptr;
        // The game retains the playback callback and resident audio pointers.
        // Keep their backing module mapped through the end of this process.
        if(stop_event && GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
            GET_MODULE_HANDLE_EX_FLAG_PIN,reinterpret_cast<LPCWSTR>(&g_lifecycle),&pinned)){
            InterlockedExchange(&g_stopping,0);
            g_worker=CreateThread(nullptr,0,worker,stop_event,0,nullptr);
        }
        if(g_worker)g_stop_event=stop_event;
        else if(stop_event)CloseHandle(stop_event);
    }
    const BOOL running=g_worker && !stopping();
    ReleaseSRWLockExclusive(&g_lifecycle);
    return running;
}

extern "C" __declspec(dllexport) BOOL WINAPI Fifa16ModStop(){
    AcquireSRWLockExclusive(&g_lifecycle);
    BOOL stopped=TRUE;
    if(g_worker){
        InterlockedExchange(&g_stopping,1);
        SetEvent(g_stop_event);
        stopped=WaitForSingleObject(g_worker,2000)==WAIT_OBJECT_0;
        if(stopped){
            CloseHandle(g_worker);
            CloseHandle(g_stop_event);
            g_worker=nullptr;
            g_stop_event=nullptr;
        }
    }
    ReleaseSRWLockExclusive(&g_lifecycle);
    return stopped;
}

BOOL APIENTRY DllMain(HMODULE dll,DWORD reason,LPVOID){
    if(reason==DLL_PROCESS_ATTACH)DisableThreadLibraryCalls(dll);
    return TRUE;
}
