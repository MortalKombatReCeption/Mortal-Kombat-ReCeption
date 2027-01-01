cmake_minimum_required(VERSION 3.16)
project(mkd_launcher C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

add_executable(mkd_launcher WIN32
    launcher_ui.c
    launcher_core.c
    launcher_pads.c
    xiso_c.c
    mkda_conv.c
    ../pc/mods.c
)

if(NOT WIN32)
    find_package(PkgConfig REQUIRED)
    pkg_check_modules(GTK3 REQUIRED gtk+-3.0)
    target_include_directories(mkd_launcher PRIVATE ${GTK3_INCLUDE_DIRS})
    target_link_libraries(mkd_launcher PRIVATE ${GTK3_LIBRARIES} ${CMAKE_DL_LIBS})
    target_compile_definitions(mkd_launcher PRIVATE _FILE_OFFSET_BITS=64)
endif()
