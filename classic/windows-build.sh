#!/usr/bin/env bash
# Build a development-only Windows x86_64 console kit from Linux.
# Run this file from classic/ on Debian 13. Prerequisites are in WINDOWS.md.
set -euo pipefail
source_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
build_dir="${WIN_BUILD_DIR:-$source_dir/build-win64}"
mkdir -p "$build_dir"
cd "$build_dir"
build_dir=$PWD
if [[ ! -f "$source_dir/classic/network.json" ]]; then
  echo 'Run this script from the Bitcoin Classic classic/ source directory.' >&2
  exit 1
fi
unset CPLUS_INCLUDE_PATH C_INCLUDE_PATH CPATH LIBRARY_PATH PKG_CONFIG_PATH CMAKE_PREFIX_PATH
target=x86_64-w64-mingw32
for tool in cmake ninja sha256sum curl tar "$target-gcc-posix" "$target-g++-posix" "$target-ar" "$target-windres" "$target-strip" "$target-objdump"; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
mkdir -p sys/usr/{include,lib/x86_64-linux-gnu/cmake} bin
# The host's Boost headers and metadata are architecture independent. Stage
# only these files to avoid adding the native system headers to MinGW.
boost_root="${BOOST_ROOT:-/usr}"
if [[ ! -d "$boost_root/include/boost" ]]; then echo 'Install libboost1.83-dev first.' >&2; exit 1; fi
if [[ ! -e sys/usr/include/boost ]]; then ln -s "$boost_root/include/boost" sys/usr/include/boost; fi
for package in Boost-1.83.0 boost_headers-1.83.0; do
  cp -R "$boost_root/lib/x86_64-linux-gnu/cmake/$package" sys/usr/lib/x86_64-linux-gnu/cmake/
done
# Pin the amalgamation and compile options to depends/packages/sqlite.mk.
if [[ ! -f sqlite.tar.gz ]]; then
  curl -fLSs --retry 2 'https://sqlite.org/2025/sqlite-autoconf-3500400.tar.gz' -o sqlite.tar.gz
fi
echo "a3db587a1b92ee5ddac2f66b3edb41b26f9c867275782d46c3a088977d6a5b18  sqlite.tar.gz" | sha256sum -c -
tar -xzf sqlite.tar.gz sqlite-autoconf-3500400/sqlite3{.c,.h,ext.h}
cp sqlite-autoconf-3500400/sqlite3{,ext}.h sys/usr/include/
"$target-gcc-posix" -O2 -g0 -DSQLITE_DQS=0 -DSQLITE_DEFAULT_MEMSTATUS=0 \
  -DSQLITE_OMIT_DEPRECATED -DSQLITE_OMIT_SHARED_CACHE -DSQLITE_OMIT_JSON \
  -DSQLITE_LIKE_DOESNT_MATCH_BLOBS -DSQLITE_OMIT_DECLTYPE -DSQLITE_OMIT_PROGRESS_CALLBACK \
  -DSQLITE_OMIT_AUTOINIT -DSQLITE_OMIT_LOAD_EXTENSION \
  -c sqlite-autoconf-3500400/sqlite3.c -o sqlite3.o
"$target-ar" rcs sys/usr/lib/libsqlite3.a sqlite3.o
cat > toolchain.cmake <<'CMAKE'
set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_PROCESSOR x86_64)
set(CMAKE_C_COMPILER x86_64-w64-mingw32-gcc-posix)
set(CMAKE_CXX_COMPILER x86_64-w64-mingw32-g++-posix)
set(CMAKE_RC_COMPILER x86_64-w64-mingw32-windres)
set(CMAKE_FIND_ROOT_PATH "${CMAKE_CURRENT_LIST_DIR}/sys/usr" "/usr/x86_64-w64-mingw32")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
set(CMAKE_EXE_LINKER_FLAGS_INIT "-static -static-libgcc -static-libstdc++")
CMAKE
cmake -S "$source_dir" -B obj -G Ninja --toolchain "$build_dir/toolchain.cmake" \
  -DBoost_DIR="$build_dir/sys/usr/lib/x86_64-linux-gnu/cmake/Boost-1.83.0" \
  -Dboost_headers_DIR="$build_dir/sys/usr/lib/x86_64-linux-gnu/cmake/boost_headers-1.83.0" \
  -DSQLite3_INCLUDE_DIR="$build_dir/sys/usr/include" -DSQLite3_LIBRARY="$build_dir/sys/usr/lib/libsqlite3.a" \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O0 -g0 -Wa,-mbig-obj" -DCMAKE_C_FLAGS_RELEASE="-O2 -g0" \
  -DBUILD_DAEMON=ON -DBUILD_CLI=ON -DBUILD_BITCOIN_BIN=OFF -DENABLE_IPC=OFF -DBUILD_TESTS=OFF \
  -DBUILD_WALLET_TOOL=ON -DENABLE_WALLET=ON -DBUILD_GUI=OFF -DWITH_CCACHE=OFF -DINSTALL_MAN=OFF \
  -DWITH_EMBEDDED_ASMAP=OFF
cmake --build obj --parallel "${JOBS:-2}" --target bitcoind bitcoin-cli bitcoin-wallet
for app in bitcoinclassicd bitcoinclassic-cli bitcoinclassic-wallet; do
  "$target-strip" --strip-all "obj/bin/$app.exe" -o "bin/$app.exe"
  "$target-objdump" -p "bin/$app.exe" | grep 'DLL Name'
done
(cd bin && sha256sum bitcoinclassic*.exe > SHA256SUMS && cat SHA256SUMS)
