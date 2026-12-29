#!/usr/bin/env python3
"""Check the header-only SDK the way a module author consumes it.

A consumer project includes <xgc/module.h> from C11 and the C++ SDK headers from C++14 and compiles with all warnings
as errors. It is built three ways: from the source tree (add_subdirectory), against an
installed prefix (find_package) and against a copy of that prefix moved elsewhere. Refused
cases are checked too: legacy xgc2 SDK aliases/headers/namespaces, a wrong major version,
a newer minor version, a missing header and a missing package file.

    sdk/tests/test_sdk.py --work-dir DIR [--prefix DIR]

With --prefix the installed package at that prefix is checked and nothing is built from the
source tree; otherwise the SDK is installed into DIR first. Needs cmake and a C and C++ compiler.
"""
import argparse
import json
import shutil
import subprocess
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2]
VERSION = "0.3.0"

C_SMOKE = r"""
#include <stddef.h>
#include <xgc/module.h>
#include <xgc/frame.h>
_Static_assert(XGC2_MODULE_ABI_MAJOR == 2 && XGC2_MODULE_ABI_MINOR == 1, "ABI version");
_Static_assert(offsetof(xgc2_host_api, wake_at_ns) > offsetof(xgc2_host_api, report), "minor 1 entries are appended");
_Static_assert(sizeof(xgc2_frame256) == 256 && sizeof(xgc2_frame2k) == 2048, "frame classes");
_Static_assert(XGC2_MODULE_MAX_PORTS == 64, "port capacity");
_Static_assert(sizeof(xgc2_sample_view) == 32, "sample view layout");
_Static_assert(sizeof(xgc2_step_ctx) == 32, "step context layout");
_Static_assert(offsetof(xgc2_step_ctx, changed_inputs) == 16, "changed_inputs offset");
_Static_assert(sizeof(xgc2_port_desc) == 40, "port descriptor layout");
int main(void) { return XGC2_OK; }
"""

CXX_SMOKE = r"""
#include <cstddef>
#include <type_traits>
#include <xgc/module.h>
#include <xgc/sdk/frame.hpp>
#include <xgc/sdk/host.hpp>
#include <xgc/sdk/test_host.hpp>
#if __has_include(<jsoncpp/json/json.h>)
#include <xgc/sdk/json_config.hpp>
#endif
static_assert(std::is_standard_layout<xgc2_host_api>::value, "host API layout");
static_assert(sizeof(xgc2_sample_view) == 32, "sample view layout");
static_assert(XGC2_MODULE_ABI_MAJOR == 2u, "ABI version");
static_assert(xgc::sdk::frameCapacity<xgc2_frame2k>() == 2032u, "frame capacity");
int main() {
  xgc2_module_entry_fn entry = nullptr;
  return entry != nullptr;
}
"""

CONSUMER = r"""
cmake_minimum_required(VERSION 3.10)
project(xgc_module_consumer LANGUAGES C CXX)
if(DEFINED XGC_MODULE_SOURCE_ROOT)
  add_subdirectory("${XGC_MODULE_SOURCE_ROOT}/sdk" sdk)
else()
  find_package(xgc_module ${SDK_VERSION} CONFIG REQUIRED PATHS "${SDK_PREFIX}/share/cmake/xgc_module" NO_DEFAULT_PATH)
endif()
if(TARGET Xgc2Module::SDK)
  message(FATAL_ERROR "legacy target Xgc2Module::SDK must not exist")
endif()
if(DEFINED Xgc2Module_EXPORTS_MAP)
  message(FATAL_ERROR "legacy variable Xgc2Module_EXPORTS_MAP must not be defined")
endif()
get_target_property(kind xgc_module::sdk TYPE)
if(NOT kind STREQUAL "INTERFACE_LIBRARY")
  message(FATAL_ERROR "xgc_module::sdk must stay a header-only INTERFACE target")
endif()
if(NOT EXISTS "${xgc_module_EXPORTS_MAP}")
  message(FATAL_ERROR "xgc_module_EXPORTS_MAP does not name a file: ${xgc_module_EXPORTS_MAP}")
endif()
get_target_property(links xgc_module::sdk INTERFACE_LINK_LIBRARIES)
if(links)
  message(FATAL_ERROR "the SDK must not bring libraries: ${links}")
endif()
add_executable(c_smoke c_smoke.c)
set_target_properties(c_smoke PROPERTIES C_STANDARD 11 C_STANDARD_REQUIRED YES C_EXTENSIONS NO)
target_compile_options(c_smoke PRIVATE -Wall -Wextra -Wpedantic -Werror)
target_link_libraries(c_smoke PRIVATE xgc_module::sdk)
add_executable(cxx_smoke cxx_smoke.cpp)
set_target_properties(cxx_smoke PROPERTIES CXX_STANDARD 14 CXX_STANDARD_REQUIRED YES CXX_EXTENSIONS NO)
target_compile_options(cxx_smoke PRIVATE -Wall -Wextra -Wpedantic -Werror)
target_link_libraries(cxx_smoke PRIVATE xgc_module::sdk)
"""

LEGACY_FIND_PACKAGE = r"""
cmake_minimum_required(VERSION 3.10)
project(legacy_xgc2_module_probe LANGUAGES NONE)
find_package(Xgc2Module CONFIG REQUIRED PATHS "${SDK_PREFIX}" "${SDK_PREFIX}/share/cmake/Xgc2Module" NO_DEFAULT_PATH)
"""

LEGACY_ALIAS_CHECK = r"""
cmake_minimum_required(VERSION 3.10)
project(legacy_xgc2_alias_probe LANGUAGES NONE)
find_package(xgc_module ${SDK_VERSION} CONFIG REQUIRED PATHS "${SDK_PREFIX}/share/cmake/xgc_module" NO_DEFAULT_PATH)
if(TARGET Xgc2Module::SDK OR DEFINED Xgc2Module_EXPORTS_MAP)
  message(FATAL_ERROR "legacy alias unexpectedly exposed")
endif()
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--work-dir', required=True, type=Path)
    parser.add_argument('--prefix', type=Path, help='check this installed prefix instead of installing from the source tree')
    args = parser.parse_args()
    work = args.work_dir.resolve()
    work.mkdir(parents=True, exist_ok=False)
    checks = []

    def run(*command, success=True, cwd=None):
        command = [str(item) for item in command]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, cwd=cwd)
        with (work / 'commands.log').open('a') as log:
            log.write(json.dumps(command) + '\n' + result.stdout + '\n')
        if (result.returncode == 0) != success:
            raise AssertionError('unexpected exit {}: {}\n{}'.format(result.returncode, command, result.stdout))
        return result.stdout

    def configure(source, build, *settings, success=True):
        # CMake 3.10 (Ubuntu 18.04) has no -S/-B, --install or --parallel: configure from the build directory.
        build.mkdir(parents=True, exist_ok=True)
        return run('cmake', *settings, source, success=success, cwd=build)

    consumer = work / 'consumer'
    consumer.mkdir()
    (consumer / 'CMakeLists.txt').write_text(CONSUMER)
    (consumer / 'c_smoke.c').write_text(C_SMOKE)
    (consumer / 'cxx_smoke.cpp').write_text(CXX_SMOKE)

    def consume(name, settings, success=True):
        build = work / ('consumer-' + name)
        configure(consumer, build, *settings, success=success)
        if not success:
            return
        run('cmake', '--build', build)
        run(build / 'c_smoke')
        run(build / 'cxx_smoke')
        checks.append(name + ': C11 and C++14 smoke builds passed with -Wall -Wextra -Wpedantic -Werror')

    if args.prefix is None:
        consume('source tree', ['-DXGC_MODULE_SOURCE_ROOT=' + str(SOURCE)])
        prefix = work / 'prefix'
        configure(SOURCE / 'sdk', work / 'sdk-build', '-DCMAKE_INSTALL_PREFIX=' + str(prefix))
        run('cmake', '--build', work / 'sdk-build', '--target', 'install')
    else:
        prefix = args.prefix.resolve()
    expected = {'include/xgc/module.h', 'include/xgc/frame.h', 'include/xgc/sdk/host.hpp', 'include/xgc/sdk/json_config.hpp',
                'include/xgc/sdk/frame.hpp', 'include/xgc/sdk/test_host.hpp'} | {'share/cmake/xgc_module/' + name for name in
                                           ('xgc_moduleConfig.cmake', 'xgc_moduleConfigVersion.cmake', 'xgc_moduleTargets.cmake', 'exports.map')}
    actual = {path.relative_to(prefix).as_posix() for path in prefix.rglob('*') if path.is_file()}
    assert expected <= actual, 'missing files: ' + str(expected - actual)
    # Negative check 1: legacy install paths must be absent.
    assert not (prefix / 'include/xgc2').exists(), 'legacy include/xgc2 exists in prefix'
    assert not (prefix / 'share/cmake/Xgc2Module').exists(), 'legacy share/cmake/Xgc2Module exists in prefix'
    assert (prefix / 'include/xgc/module.h').read_bytes() == (SOURCE / 'include/xgc/module.h').read_bytes(), 'header differs from the source'
    for name in ('host', 'json_config', 'frame', 'test_host'):
        assert (prefix / 'include/xgc/sdk' / (name + '.hpp')).read_bytes() == (SOURCE / 'sdk/include/xgc/sdk' / (name + '.hpp')).read_bytes(), name + '.hpp differs from the source'
    for path in (prefix / 'share/cmake/xgc_module').iterdir():
        text = path.read_text()
        assert str(SOURCE) not in text, path.name + ' leaks the source path'
        assert 'Xgc2Module' not in text, path.name + ' leaks legacy Xgc2Module'
    consume('installed prefix', ['-DSDK_PREFIX=' + str(prefix), '-DSDK_VERSION=' + VERSION])
    relocated = work / 'relocated'
    shutil.copytree(prefix, relocated)
    consume('relocated prefix', ['-DSDK_PREFIX=' + str(relocated), '-DSDK_VERSION=' + VERSION])

    # Negative check 2: find_package(Xgc2Module) must fail.
    legacy_pkg = work / 'legacy-find-package'
    legacy_pkg.mkdir()
    (legacy_pkg / 'CMakeLists.txt').write_text(LEGACY_FIND_PACKAGE)
    configure(legacy_pkg, work / 'legacy-find-package-build', '-DSDK_PREFIX=' + str(relocated), success=False)

    # Negative check 3: Xgc2Module::SDK and Xgc2Module_EXPORTS_MAP must remain undefined.
    legacy_alias = work / 'legacy-alias-check'
    legacy_alias.mkdir()
    (legacy_alias / 'CMakeLists.txt').write_text(LEGACY_ALIAS_CHECK)
    configure(legacy_alias, work / 'legacy-alias-check-build', '-DSDK_PREFIX=' + str(relocated), '-DSDK_VERSION=' + VERSION, success=True)

    # Negative checks 4-7: old headers and old C++ namespace must fail to compile.
    neg_dir = work / 'legacy-compile-negatives'
    neg_dir.mkdir()
    neg_cases = [
        ('legacy-module-h', 'cc', ['-std=c11', '-c', '-I' + str(relocated / 'include')], 'c', '#include <xgc2/module.h>\nint main(void){return 0;}\n'),
        ('legacy-frame-h', 'cc', ['-std=c11', '-c', '-I' + str(relocated / 'include')], 'c', '#include <xgc2/frame.h>\nint main(void){return 0;}\n'),
        ('legacy-sdk-host-hpp', 'c++', ['-std=c++14', '-c', '-I' + str(relocated / 'include')], 'cpp', '#include <xgc2/sdk/host.hpp>\nint main(){return 0;}\n'),
        ('legacy-namespace-xgc2-sdk', 'c++', ['-std=c++14', '-c', '-I' + str(relocated / 'include')], 'cpp', '#include <xgc/sdk/frame.hpp>\nstatic_assert(xgc2::sdk::frameCapacity<xgc2_frame2k>() == 2032u, "old ns");\nint main(){return 0;}\n'),
    ]
    for case_name, compiler, flags, ext, code in neg_cases:
        src = neg_dir / f'{case_name}.{ext}'
        obj = neg_dir / f'{case_name}.o'
        src.write_text(code)
        run(compiler, *flags, src, '-o', obj, success=False)
    checks.append('legacy xgc2 SDK negative controls (absent paths, find_package, target/var, headers, xgc2::sdk namespace) all rejected')

    # Refusals.
    consume('other major version', ['-DSDK_PREFIX=' + str(relocated), '-DSDK_VERSION=99.0.0'], success=False)
    consume('newer minor version', ['-DSDK_PREFIX=' + str(relocated), '-DSDK_VERSION=0.99.0'], success=False)
    header = relocated / 'include/xgc/module.h'
    original = header.read_bytes()
    header.unlink()
    try:
        build = work / 'consumer-missing-header'
        configure(consumer, build, '-DSDK_PREFIX=' + str(relocated), '-DSDK_VERSION=' + VERSION)
        run('cmake', '--build', build, success=False)
    finally:
        header.write_bytes(original)
    (relocated / 'share/cmake/xgc_module/xgc_moduleConfig.cmake').unlink()
    consume('missing package file', ['-DSDK_PREFIX=' + str(relocated), '-DSDK_VERSION=' + VERSION], success=False)
    checks.extend(['a wrong major version, a newer minor version, a missing header and a missing package file are refused'])
    print(json.dumps({'checks': checks}, indent=2))


if __name__ == '__main__':
    main()
