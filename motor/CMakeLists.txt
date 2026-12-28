cmake_minimum_required(VERSION 3.20)
project(motor_psp LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_executable(motor_cli
    src/main.cpp
    src/ybus.cpp
    src/flujo_potencia.cpp
    src/falla.cpp
    src/temas.cpp
)

target_include_directories(motor_cli PRIVATE
    include
    third_party
)

if(MSVC)
    target_compile_options(motor_cli PRIVATE /W4 /O2)
else()
    target_compile_options(motor_cli PRIVATE -Wall -Wextra -O2)
endif()

# Directorio de salida: motor/build/motor_cli(.exe)
set_target_properties(motor_cli PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}"
)
