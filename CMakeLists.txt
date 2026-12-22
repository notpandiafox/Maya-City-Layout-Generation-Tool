cmake_minimum_required(VERSION 3.25)
project(citylayout LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# The generator spec's "What the C++ node copies": no fused multiply-add, no fast-math.
if(MSVC)
  add_compile_options(/fp:precise /W4 /WX /permissive-)
else()
  add_compile_options(-ffp-contract=off -fno-fast-math -Wall -Wextra -pedantic -Werror)
endif()
if(MINGW)
  add_link_options(-static)  # runs without MinGW's DLLs on PATH
endif()

option(CITYLAYOUT_COVERAGE "gcov counters for gcovr (GCC only)" OFF)
if(CITYLAYOUT_COVERAGE)
  add_compile_options(--coverage)
  add_link_options(--coverage)
endif()

add_library(citylayout_core STATIC
  cpp/core/generator.cpp cpp/core/geometry.cpp cpp/core/influence.cpp cpp/core/lots.cpp cpp/core/model.cpp
  cpp/core/rng.cpp)
target_include_directories(citylayout_core PUBLIC cpp/core)

add_executable(citylayout_cli cpp/cli/main.cpp)
target_link_libraries(citylayout_cli PRIVATE citylayout_core)
# $<1:...> stops multi-config generators (Visual Studio) adding a Release/ folder.
set_target_properties(citylayout_cli PROPERTIES RUNTIME_OUTPUT_DIRECTORY $<1:${CMAKE_BINARY_DIR}/bin>)

# The Maya node, cityLayout.mll, with MSVC when Maya 2027's devkit is here (not on CI).
set(MAYA_LOCATION "$ENV{MAYA_LOCATION}")
if(NOT MAYA_LOCATION)
  set(MAYA_LOCATION "C:/Program Files/Autodesk/Maya2027")
endif()
if(MSVC AND EXISTS "${MAYA_LOCATION}/include/maya/MFnPlugin.h" AND EXISTS "${MAYA_LOCATION}/lib/OpenMaya.lib")
  add_library(cityLayout SHARED cpp/node/plugin.cpp)
  target_include_directories(cityLayout SYSTEM PRIVATE "${MAYA_LOCATION}/include")
  target_compile_definitions(cityLayout PRIVATE NT_PLUGIN REQUIRE_IOSTREAM _USE_MATH_DEFINES)
  target_link_libraries(cityLayout PRIVATE citylayout_core
    "${MAYA_LOCATION}/lib/OpenMaya.lib" "${MAYA_LOCATION}/lib/Foundation.lib")
  set_target_properties(cityLayout PROPERTIES SUFFIX ".mll"
    RUNTIME_OUTPUT_DIRECTORY $<1:${CMAKE_BINARY_DIR}/plug-ins>)
endif()
