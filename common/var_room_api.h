#pragma once
#include <cstdint>

namespace var_room {
inline constexpr float anchorHeight = -1700.f;
struct View {
    uint32_t size=sizeof(View),version=1;
    uint64_t tick=0;
    float matrix[16]{},fov=0;
};
struct Request {
    uint32_t size=sizeof(Request),version=1;
    uint64_t id=0,tick=0;
    uint32_t phase=0,flags=0;
};
inline constexpr uint32_t Video=1;
enum ReadyFlags : uint32_t { Eligible=1, Bound=2 };

struct Ready {
    uint32_t size = sizeof(Ready);
    uint32_t version = 2;
    uint64_t scene = 0;
    uint64_t tick = 0;
    uint32_t flags=0,reserved=0;
};

inline bool eligible(const Ready& room,uint64_t scene,uint64_t now){
    return room.size==sizeof(Ready)&&room.version==2&&scene&&room.scene==scene&&
           now>=room.tick&&now-room.tick<=500&&(room.flags&Eligible)!=0;
}
inline bool fresh(const Ready& room, uint64_t scene, uint64_t now) {
    return eligible(room,scene,now)&&(room.flags&Bound)!=0;
}
}
