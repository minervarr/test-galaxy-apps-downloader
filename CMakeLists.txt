# test_GalaxyAppsDownloader: tests of GalaxyAppsDownloader (Python package `galaxyapps`, unittest).
# The reusable core (package galaxyapps) lives in a SIBLING repository (src_GalaxyAppsDownloader); the developer CLI (galaxyapps_cli) is in cli/ here; the documentation in doc_GalaxyAppsDownloader.
# Nothing is nested; override the paths with the cache variables below.
#
#   cmake -S test_GalaxyAppsDownloader -B build && ctest --test-dir build --output-on-failure
cmake_minimum_required(VERSION 3.22.1)
project(galaxyapps_downloader_tests_root NONE)

set(GAD_SRC_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../src_GalaxyAppsDownloader" CACHE PATH
    "Path of the GalaxyAppsDownloader program repository (src_GalaxyAppsDownloader)")
set(GAD_DOC_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../doc_GalaxyAppsDownloader" CACHE PATH
    "Path of the GalaxyAppsDownloader documentation repository (doc_GalaxyAppsDownloader)")
get_filename_component(GAD_SRC_DIR "${GAD_SRC_DIR}" ABSOLUTE BASE_DIR "${CMAKE_BINARY_DIR}")
get_filename_component(GAD_DOC_DIR "${GAD_DOC_DIR}" ABSOLUTE BASE_DIR "${CMAKE_BINARY_DIR}")
if(NOT EXISTS "${GAD_SRC_DIR}/galaxyapps/__init__.py")
  message(FATAL_ERROR
    "test_GalaxyAppsDownloader: the program (src_GalaxyAppsDownloader) was not found at '${GAD_SRC_DIR}'.\n"
    "Clone/place src_GalaxyAppsDownloader next to test_GalaxyAppsDownloader, or pass -DGAD_SRC_DIR=/path/to/src_GalaxyAppsDownloader.")
endif()
if(NOT EXISTS "${GAD_DOC_DIR}/docs")
  message(STATUS "test_GalaxyAppsDownloader: doc_GalaxyAppsDownloader not found at '${GAD_DOC_DIR}' (no test needs it).")
endif()

enable_testing()
find_package(Python3 3.9 REQUIRED COMPONENTS Interpreter)

# The original had no ctest: the suite was run by hand with
#   python -m unittest discover -s tests -v   (46 tests, no network; one runs a local HTTP server).
# Registered as ONE ctest test (the pytest-compatible discovery is not needed: plain unittest).
add_test(NAME galaxyapps_unittest
         COMMAND ${Python3_EXECUTABLE} -B -m unittest discover -s ${CMAKE_CURRENT_SOURCE_DIR}/tests -t ${CMAKE_CURRENT_SOURCE_DIR}/tests -v)
set_tests_properties(galaxyapps_unittest PROPERTIES
    ENVIRONMENT "PYTHONPATH=${GAD_SRC_DIR}\:${CMAKE_CURRENT_SOURCE_DIR}/cli;PYTHONDONTWRITEBYTECODE=1"
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")
