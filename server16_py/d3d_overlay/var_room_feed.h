#pragma once
#include <d3d11.h>
#include <wrl/client.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <deque>
#include <vector>
namespace var_feed {using Microsoft::WRL::ComPtr;}
#include "var_room_idle.h"
#include "var_room_light.h"
#include "var_room_assets.h"

namespace var_feed {
inline constexpr unsigned maxMonitors=12,intervalMs=RoomLight::videoIntervalMs;
struct Rect {uint32_t x,y,w,h;};
struct Layout {
    uint32_t size=0,indices=0,count=0,markerX=0,markerY=0;
    uint8_t marker[16]{};
    std::array<Rect,maxMonitors> rect{};
};
inline bool loadLayout(const wchar_t* path,Layout& layout){
    FILE* file=nullptr;if(_wfopen_s(&file,path,L"rb")||!file)return false;
    char magic[8]{};Layout data{};
    const bool read=fread(magic,1,8,file)==8&&!memcmp(magic,"VARRPL01",8)&&
        fread(&data.size,1,36,file)==36&&data.count>0&&data.count<=maxMonitors&&
        fread(data.rect.data(),sizeof(Rect),data.count,file)==data.count&&fgetc(file)==EOF;
    fclose(file);
    if(!read||data.size!=4096||data.indices<60000||data.indices>300000)return false;
    for(unsigned i=0;i<data.count;++i){
        const auto& r=data.rect[i];
        if(((r.x|r.y|r.w|r.h)&15u)||r.w<256||r.w>1280||r.h<128||r.h>720||
           r.x>data.size-r.w||r.y>data.size-r.h)return false;
    }
    layout=data;return true;
}

class Replay {
    using ReadRequest=BOOL(WINAPI*)(var_room::Request*);
    using ReadRoom=BOOL(WINAPI*)(var_room::Ready*);
    ReadRequest readRequest=nullptr;
    ReadRoom readRoom=nullptr;
    Layout layout;
    RoomAssets assets;
    SeatedIdle seated;
    RoomLight lights;
    wchar_t modelPath[MAX_PATH]{},texturePath[MAX_PATH]{};
    SRWLOCK lock=SRWLOCK_INIT;
    var_room::Request request;
    uint64_t activeRequest=0,nextCapture=0,nextWarm=0,missing=0,performanceStart=0;
    std::atomic<uint64_t> publishedRequest{0},publishedTick{0};
    unsigned presentFrames=0,capturedFrames=0;
    bool loadedIdle=false,gpuPrepared=false,ready=false,playing=false,lightLogged=false;
    void(*logger)(const char*)=nullptr;
    bool warm(ID3D11DeviceContext* ctx,uint64_t now){
        ComPtr<ID3D11Device> device;ctx->GetDevice(&device);
        if(gpuPrepared&&assets.loaded(device.Get()))return true;
        if(now<nextWarm)return false;nextWarm=now+1000;
        gpuPrepared=false;
        if(!loadedIdle||!assets.load(device.Get(),modelPath,texturePath)||assets.indexCount!=layout.indices||
           !lights.prepare(ctx)||!seated.prepare(ctx,assets.vertices.Get()))return false;
        lights.geometry(assets.vertices.Get(),assets.indices.Get(),assets.indexCount);
        gpuPrepared=true;
        if(logger)logger("VAR_SCENE_GPU_READY: room, textures, lights and referees preloaded");
        return true;
    }
public:
    void init(const wchar_t* path,void(*log)(const char*)){
        if(!loadLayout(path,layout))return;logger=log;
        wchar_t directory[MAX_PATH]{};wcscpy_s(directory,path);
        auto* leaf=wcsrchr(directory,L'\\');if(!leaf){layout={};return;}*leaf=0;
        wchar_t idlePath[MAX_PATH]{};
        _snwprintf_s(modelPath,_countof(modelPath),_TRUNCATE,L"%s\\model.rx3",directory);
        _snwprintf_s(texturePath,_countof(texturePath),_TRUNCATE,L"%s\\textures.rx3",directory);
        _snwprintf_s(idlePath,_countof(idlePath),_TRUNCATE,L"%s\\idle.bin",directory);
        loadedIdle=seated.load(idlePath);
        if(logger)logger("VAR_FEED_READY: revision=3, native D3D11.1 isolated passes, 1280x720, synchronized opening snapshot");
    }
    BOOL presentationReady(uint64_t id){
        if(!id||publishedRequest.load(std::memory_order_acquire)!=id)return FALSE;
        const auto now=GetTickCount64();
        const auto tick=publishedTick.load(std::memory_order_relaxed);
        return now>=tick&&now-tick<=500?TRUE:FALSE;
    }
    void present(ID3D11DeviceContext* ctx,IDXGISwapChain* chain,uint64_t now){
        if(!layout.size||!ctx||!TryAcquireSRWLockExclusive(&lock))return;
        // Create our depth views on the same native device that draws them.
        // Passing an old ReShade-wrapped DSV to a native context is invalid.
        clubgfx::NativeContext native(ctx);ctx=native.value;
        if(!readRoom){auto module=GetModuleHandleW(L"var_cabin.dll");if(module)readRoom=reinterpret_cast<ReadRoom>(GetProcAddress(module,"Fifa16ReadVarRoom"));}
        if(!readRequest){auto module=GetModuleHandleW(L"extra_scenes.dll");if(module)readRequest=reinterpret_cast<ReadRequest>(GetProcAddress(module,"Fifa16ReadVarPresentationRequest"));}
        var_room::Ready room;
        const bool reported=readRoom&&readRoom(&room);now=GetTickCount64();
        const bool eligible=reported&&var_room::eligible(room,room.scene,now);
        var_room::Request next;
        if(readRequest&&readRequest(&next)&&next.size==sizeof(next)&&next.version==1)request=next;
        now=GetTickCount64();
        const unsigned phase=eligible&&now>=request.tick&&now-request.tick<=500?request.phase:0;
        // No GPU preload/capture while the producer has no enabled VAR cut.
        if(phase)warm(ctx,now);
        if(phase==1&&activeRequest!=request.id){
            activeRequest=request.id;lights.clearVideo();ready=false;playing=false;nextCapture=0;lightLogged=false;
        }
        if(phase==0){
            ready=false;playing=false;
            if(!missing)missing=now;
            if(now-missing>=1500&&activeRequest){
                if(logger)logger("VAR_VIDEO_CACHE_RELEASED: selected scene finished");
                lights.clearVideo();activeRequest=0;
            }
        }else missing=0;
        if(phase==1&&activeRequest&&gpuPrepared){
            if((request.flags&var_room::Video)&&now>=nextCapture){
                nextCapture=now+intervalMs;
                if(lights.captureVideo(ctx,chain))++capturedFrames;
            }
            const bool available=(!(request.flags&var_room::Video)||lights.videoFrames()>=RoomLight::minimumVideoFrames)&&lights.prepareSurface(ctx,chain);
            if(available&&!ready&&logger)logger("VAR_PRESENTATION_READY: complete room and monitor frames acknowledged");
            ready=available;
        }
        if(phase==2&&request.id==activeRequest&&ready&&gpuPrepared){
            if(!playing){
                playing=true;lights.beginVideo(now);
                if(logger){
                    char message[160];sprintf_s(message,"VAR_VIDEO_PLAYBACK: request=%llu previous_frames=%zu interval_ms=%u",
                        activeRequest,lights.videoFrames(),intervalMs);logger(message);
                }
            }
            const bool drawn=lights.present(ctx,chain,now,assets.view.Get(),layout.rect.data(),layout.count,&seated);
            if(drawn&&!lightLogged){
                if(logger)logger("VAR_REALTIME_SHADOWS_ACTIVE: fully loaded room, 720p GPU monitors and animated referees");
                lightLogged=true;
            }
            if(!drawn)ready=false;
        }
        if(ready&&phase&&gpuPrepared){
            publishedTick.store(GetTickCount64(),std::memory_order_relaxed);
            publishedRequest.store(activeRequest,std::memory_order_release);
        }else publishedRequest.store(0,std::memory_order_release);
        if(!performanceStart)performanceStart=now;++presentFrames;
        if(logger&&now-performanceStart>=5000){
            char message[256];
            sprintf_s(message,"VAR_PERF: present_fps=%.1f mode=%u captured=%u gpu_frames=%zu ready=%u ui_passes=%u ui_restores=%u state_hr=0x%08X",
                presentFrames*1000./double(now-performanceStart),phase,capturedFrames,lights.videoFrames(),unsigned(ready),lights.graphicsPasses(),lights.graphicsRestores(),unsigned(lights.graphicsError()));
            logger(message);performanceStart=now;presentFrames=capturedFrames=0;
        }
        ReleaseSRWLockExclusive(&lock);
    }
};
}
