cmake_minimum_required(VERSION 3.16)
project(mkd_pc C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

find_package(SDL2 REQUIRED)
find_package(OpenGL REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(FFMPEG REQUIRED libavformat libavcodec libswscale libswresample libavutil)

add_executable(mkd_pc
    main.c
    recomp_gl.c
    recomp_sfd.c
    krnl_shim.c
    xinput_sdl.c
    ctl_route.c
    ssf.c
    sec.c
    tex_gl.c
    rw_clump.c
    audio_sdl.c
    pselect_pc.c
    bugreport_pc.c
    kreate_pc.c
    mods.c
    audio_decode.c
    texmod.c
    proc.c
)

target_include_directories(mkd_pc PRIVATE ${SDL2_INCLUDE_DIRS} ${FFMPEG_INCLUDE_DIRS} ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(mkd_pc PRIVATE ${SDL2_LIBRARIES} ${FFMPEG_LIBRARIES} OpenGL::GL m pthread -Wl,--disable-new-dtags)
set_target_properties(mkd_pc PROPERTIES
    BUILD_WITH_INSTALL_RPATH TRUE
    INSTALL_RPATH "\$ORIGIN/lib"
)

if(WIN32)
    target_link_libraries(mkd_pc PRIVATE ws2_32)
endif()
