# test-galaxy-apps-downloader: tests of GalaxyAppsDownloader (Python package `galaxyapps`, unittest).
# The program lives in a SIBLING repository (src-galaxy-apps-downloader); the documentation in doc-galaxy-apps-downloader.
# Nothing is nested; override the paths with the cache variables below.
#
#   cmake -S test-galaxy-apps-downloader -B build && ctest --test-dir build --output-on-failure
cmake_minimum_required(VERSION 3.22.1)
project(galaxyapps_downloader_tests_root NONE)

set(GAD_SRC_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../src-galaxy-apps-downloader" CACHE PATH
    "Path of the GalaxyAppsDownloader program repository (src-galaxy-apps-downloader)")
set(GAD_DOC_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../doc-galaxy-apps-downloader" CACHE PATH
    "Path of the GalaxyAppsDownloader documentation repository (doc-galaxy-apps-downloader)")
get_filename_component(GAD_SRC_DIR "${GAD_SRC_DIR}" ABSOLUTE BASE_DIR "${CMAKE_BINARY_DIR}")
get_filename_component(GAD_DOC_DIR "${GAD_DOC_DIR}" ABSOLUTE BASE_DIR "${CMAKE_BINARY_DIR}")
if(NOT EXISTS "${GAD_SRC_DIR}/pyproject.toml" OR NOT EXISTS "${GAD_SRC_DIR}/galaxyapps/__init__.py")
  message(FATAL_ERROR
    "test-galaxy-apps-downloader: the program (src-galaxy-apps-downloader) was not found at '${GAD_SRC_DIR}'.\n"
    "Clone/place src-galaxy-apps-downloader next to test-galaxy-apps-downloader, or pass -DGAD_SRC_DIR=/path/to/src-galaxy-apps-downloader.")
endif()
if(NOT EXISTS "${GAD_DOC_DIR}/docs")
  message(STATUS "test-galaxy-apps-downloader: doc-galaxy-apps-downloader not found at '${GAD_DOC_DIR}' (no test needs it).")
endif()

enable_testing()
find_package(Python3 3.9 REQUIRED COMPONENTS Interpreter)

# The original had no ctest: the suite was run by hand with
#   python -m unittest discover -s tests -v   (46 tests, no network; one runs a local HTTP server).
# Registered as ONE ctest test (the pytest-compatible discovery is not needed: plain unittest).
add_test(NAME galaxyapps_unittest
         COMMAND ${Python3_EXECUTABLE} -B -m unittest discover -s ${CMAKE_CURRENT_SOURCE_DIR}/tests -t ${CMAKE_CURRENT_SOURCE_DIR}/tests -v)
set_tests_properties(galaxyapps_unittest PROPERTIES
    ENVIRONMENT "PYTHONPATH=${GAD_SRC_DIR};PYTHONDONTWRITEBYTECODE=1"
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")
