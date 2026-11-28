#pragma once
#include "lineup_individual_offsets.h"
// Observation only. Every voice remains a separate request chosen by FIFA.
namespace individual_trace {
static std::mutex mutex;
static unsigned long long count=0,intros=0;
static uint64_t last_offset=0;
static DWORD last_player=0,last_variant=0;
static void observe(const std::wstring& bank,uint64_t offset){
 if(bank!=L"audiodata/speechdata/por_br/por_br_bank.sbs")return;
 if(offset>=290072288&&offset<=290099040){
  for(auto at:{290072288ull,290078976ull,290085664ull,290092352ull,290099040ull})if(offset==at){std::lock_guard<std::mutex> lock(mutex);++intros;return;}
 }
 const auto entry=std::lower_bound(std::begin(individual_offsets),std::end(individual_offsets),offset,[](const IndividualOffset& a,uint64_t b){return a.offset<b;});
 if(entry==std::end(individual_offsets)||entry->offset!=offset)return;
 std::lock_guard<std::mutex> lock(mutex);++count;last_offset=offset;last_player=entry->player;last_variant=entry->variant;
}
static void flush(const wchar_t* root){
 static unsigned long long prior=~0ull,prior_intros=~0ull;
 std::lock_guard<std::mutex> lock(mutex);if(prior==count&&prior_intros==intros)return;
 wchar_t path[32768]{};swprintf_s(path,L"%sModCarrerMode\\runtime\\lineup_individual_status.json",root);FILE* f=nullptr;
 if(!_wfopen_s(&f,path,L"wb")){
  fprintf(f,"{\"mode\":\"native_individual_player_events\",\"concatenation\":false,\"pid\":%lu,\"individual_calls\":%llu,\"team_intros\":%llu,\"last_offset\":%llu,\"last_player_id\":%lu,\"last_variant\":%lu}\n",GetCurrentProcessId(),count,intros,last_offset,last_player,last_variant);fclose(f);prior=count;prior_intros=intros;
 }
}
}
