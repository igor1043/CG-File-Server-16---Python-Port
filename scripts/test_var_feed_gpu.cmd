@echo off
setlocal
call "C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
if not defined VAR_FEED_TEST_OUTPUT set "VAR_FEED_TEST_OUTPUT=%TEMP%\server16_var_feed_gpu_test"
if not defined VAR_FEED_TEST_ASSETS set "VAR_FEED_TEST_ASSETS=U:\fifa 16\data\sceneassets\var_room\feed.bin"
if not exist "%VAR_FEED_TEST_OUTPUT%" mkdir "%VAR_FEED_TEST_OUTPUT%"
pushd "%VAR_FEED_TEST_OUTPUT%"
cl /nologo /O2 /W4 /WX /LD /EHsc /std:c++17 "%~dp0..\tests\var_feed_gpu\camera_fixture.cpp" /Fe:extra_scenes.dll
if errorlevel 1 exit /b 1
cl /nologo /O2 /W4 /WX /LD /EHsc /std:c++17 "%~dp0..\tests\var_feed_gpu\room_fixture.cpp" /Fe:var_cabin.dll
if errorlevel 1 exit /b 1
cl /nologo /O2 /W3 /EHsc /std:c++17 "%~dp0..\tests\var_feed_gpu\test_gpu.cpp" /Fe:test_gpu.exe /link d3d11.lib dxgi.lib d3dcompiler.lib user32.lib
if errorlevel 1 exit /b 1
test_gpu.exe "%VAR_FEED_TEST_ASSETS%"
set result=%errorlevel%
popd
exit /b %result%
