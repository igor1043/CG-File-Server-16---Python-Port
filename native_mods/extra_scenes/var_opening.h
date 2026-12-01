#pragma once
#include <cstdint>
#include <cstring>
#include <iterator>
#include "scene_math.h"
#include "../../common/var_room_api.h"

namespace extra {
struct OpeningSample {
    uint64_t fixture = 0;
    uint64_t assignment = 0;
    bool opening = false;
    bool played = false;
};

inline bool openingPage(const char* page) {
    return page && (!page[0] || !std::strcmp(page,"game/screens/match/match"));
}

inline bool openingCamera(const char* name) {
    if(!name || !name[0] || !std::strcmp(name,"ic")) return false;
    return !std::strstr(name,"stadiumpan") && !std::strstr(name,"stadium beauty") && !std::strstr(name,"broadcast pos") &&
           !std::strstr(name,"replay") && !std::strstr(name,"fake kickoff");
}

class OpeningRoomCut {
    uint64_t fixture_ = 0, nativeSince_ = 0, start_ = 0;
    bool used_ = false, played_ = false, decided_ = false, selected_ = false;
    bool restarting(OpeningSample sample)const{
        return sample.fixture&&(fixture_!=sample.fixture||(sample.opening&&played_));
    }
public:
    bool active() const { return start_ != 0; }
    bool used() const { return used_; }
    bool decided() const { return decided_; }
    bool deciding(OpeningSample sample)const{return !decided_||restarting(sample);}
    bool selected() const { return decided_&&selected_; }
    void stop() { start_ = 0; }
    void abort() { stop();nativeSince_=0; }

    bool offer(OpeningSample sample, bool ready, uint64_t now, unsigned delayMs, unsigned durationMs,bool selected=true) {
        if(restarting(sample)) {
            *this={};fixture_=sample.fixture;
        }
        if(sample.played)played_=true;
        if(!sample.opening || !sample.fixture || !sample.assignment) {
            abort();
            return false;
        }
        if(!decided_){decided_=true;selected_=selected;}
        if(!nativeSince_)nativeSince_=now;
        if(active()) {
            if(!ready || now<start_ || now-start_>=durationMs)stop();
            return active();
        }
        return selected_ && !used_ && ready && now>=nativeSince_ && now-nativeSince_>=delayMs;
    }
    void applied(uint64_t now) {
        if(!start_)start_=now;
        used_=true;
    }
    uint64_t elapsed(uint64_t now) const {
        return start_ && now>=start_ ? now-start_ : 0;
    }
};

struct RoomLens {
    Vec eye, target, travel;
    float fov;
};

inline constexpr RoomLens roomLenses[] = {
    {{0,42,582}, {0,29,-142}, {12,3,-30}, .818f},
    {{-137,48,557}, {17,31,-125}, {24,-4,-26}, .827f},
    {{121,46,555}, {-12,30,-125}, {-22,-3,-28}, .827f},
    {{-323,43,448}, {18,30,-108}, {30,3,-26}, .848f},
    {{331,45,446}, {-19,31,-109}, {-28,5,-29}, .848f},
    {{73,36,461}, {-2,35,-135}, {-22,8,-15}, .868f},
    {{-390,67,220}, {35,27,-88}, {28,-10,-58}, .94f},
    {{390,78,235}, {-35,27,-88}, {-28,-18,-55}, .94f},
    {{0,178,325}, {0,5,-87}, {55,-48,-30}, .99f},
    {{-116,34,256}, {-212,18,-72}, {-48,7,-25}, .89f},
    {{120,45,268}, {212,18,-72}, {46,-8,-27}, .89f},
};

struct RoomSequence {
    unsigned first=0, second=3;
    static RoomSequence choose(uint32_t seed) {
        const unsigned first=seed%3u, other=(seed/3u)%(unsigned(std::size(roomLenses))-3u);
        return {first,3u+other};
    }
    unsigned shot(uint64_t elapsed,unsigned duration) const {
        return elapsed*2u<duration?first:second;
    }
};

inline bool roomCamera(RoomSequence sequence,uint64_t elapsed,unsigned duration,Camera& camera) {
    if(!duration||sequence.first>=3||sequence.second<3||sequence.second>=std::size(roomLenses))return false;
    const bool first=elapsed*2u<duration;
    const float progress=std::clamp(2.f*static_cast<float>(elapsed)/static_cast<float>(duration)-
                                    (first?0.f:1.f),0.f,1.f);
    const float s=progress*progress*(3.f-2.f*progress);
    const auto& lens=roomLenses[first?sequence.first:sequence.second];
    const Vec base{0,var_room::anchorHeight,0};
    camera.eye=base+lens.eye+lens.travel*s;
    camera.target=base+lens.target;
    camera.fov=lens.fov;
    return aim(camera);
}
}
