cmake_minimum_required(VERSION 3.10)
project(xgc_module VERSION 0.3.0 LANGUAGES NONE)

# Header-only SDK: include/xgc/module.h (the module ABI), include/xgc/frame.h (the byte frame convention) and the
# C++ module SDK in sdk/include/xgc/sdk/ (host.hpp, json_config.hpp, frame.hpp and the in-test host test_host.hpp).
# Consumers either install the package (find_package(xgc_module CONFIG REQUIRED)) or add this
# directory from their own project (add_subdirectory(<xgc-module>/sdk)). Both give the
# imported INTERFACE target xgc_module::sdk; there is no library to link.
set(sdk_package_dir "share/cmake/xgc_module")

add_library(xgc_module_sdk INTERFACE)
add_library(xgc_module::sdk ALIAS xgc_module_sdk)
set_target_properties(xgc_module_sdk PROPERTIES EXPORT_NAME sdk)
target_include_directories(xgc_module_sdk INTERFACE
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/../include>
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>)

# The linker version script every module uses: it exports xgc2_module_entry and nothing else. Consumers read its
# path from xgc_module_EXPORTS_MAP (set by the package file, or here when the SDK is added as a subdirectory).
get_directory_property(sdk_has_parent PARENT_DIRECTORY)
if(sdk_has_parent)
  set(xgc_module_EXPORTS_MAP "${CMAKE_CURRENT_SOURCE_DIR}/exports.map" PARENT_SCOPE)
endif()
install(FILES exports.map DESTINATION "${sdk_package_dir}")
install(FILES ../include/xgc/module.h ../include/xgc/frame.h DESTINATION include/xgc)
install(DIRECTORY include/xgc/sdk DESTINATION include/xgc)
install(TARGETS xgc_module_sdk EXPORT xgc_moduleTargets)
install(EXPORT xgc_moduleTargets NAMESPACE xgc_module:: DESTINATION "${sdk_package_dir}")

# The version file is written by hand: write_basic_package_version_file(ARCH_INDEPENDENT)
# needs CMake 3.14 and Ubuntu 18.04 has 3.10.
configure_file(cmake/xgc_moduleConfig.cmake.in "${CMAKE_CURRENT_BINARY_DIR}/xgc_moduleConfig.cmake" @ONLY)
configure_file(cmake/xgc_moduleConfigVersion.cmake.in "${CMAKE_CURRENT_BINARY_DIR}/xgc_moduleConfigVersion.cmake" @ONLY)
install(FILES
  "${CMAKE_CURRENT_BINARY_DIR}/xgc_moduleConfig.cmake"
  "${CMAKE_CURRENT_BINARY_DIR}/xgc_moduleConfigVersion.cmake"
  DESTINATION "${sdk_package_dir}")
