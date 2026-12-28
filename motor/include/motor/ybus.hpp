// Matriz de admitancias nodales (Ybus).
// Equivalente al calculo GetYBus de PSP-UFU (ElectricCalculation.cpp) para
// lineas y transformadores de dos devanados con modelo pi.
#pragma once

#include <complex>
#include <vector>

#include "motor/linalg.hpp"
#include "motor/modelo.hpp"

namespace motor {

// Construye la Ybus (n x n). Si incluirShunts es false devuelve solo la parte
// serie (se usa para B' en el metodo desacoplado).
MatrizCompleja construirYbus(const Sistema& sis, bool incluirShunts = true);

}  // namespace motor
