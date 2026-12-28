// Calculo de fallas en barra y nivel de cortocircuito.
// Sigue el planteamiento de PSP-UFU (simulation/Fault.cpp): componentes
// simetricas con Zbus de secuencia positiva, negativa y cero.
// El modelo de maquina es el del programa Python (nucleo/fallas.py):
// generador como fuente tras reactancia X1 = X2 = xgen y X0 = x0gen.
// Las lineas usan Z2 = Z1 y Z0 = z0Factor * Z1; la capacitancia solo entra
// en secuencia positiva y negativa.
#pragma once

#include <complex>
#include <string>
#include <vector>

#include "motor/modelo.hpp"
#include "motor/ybus.hpp"

namespace motor {

struct ResultadoFalla {
    std::string tipo;
    std::string nombreTipo;
    int barra = 0;                  // indice 0..n-1 de la barra fallada
    int barraId = 0;
    double zf = 0.0;                // impedancia de falla [pu]
    std::complex<double> vPrefalla; // tension previa en la barra fallada

    std::complex<double> z1, z2, z0;           // Thevenin de cada secuencia [pu]
    std::complex<double> i1, i2, i0;           // corrientes de secuencia [pu]
    std::complex<double> ia, ib, ic;           // corrientes de fase [pu]

    std::vector<std::complex<double>> v1, v2, v0;  // tensiones de secuencia [pu]
    std::vector<std::complex<double>> va, vb, vc;  // tensiones de fase [pu]
    std::vector<double> sccMva;                    // nivel de cortocircuito [MVA]

    // Redes de secuencia completas (para mostrar el metodo paso a paso).
    MatrizCompleja yBus1, yBus2, yBus0;            // Ybus de secuencia [pu]
    MatrizCompleja zBus1, zBus2, zBus0;            // Zbus = Ybus^-1 [pu]

    double corrienteMaxPu() const;
};

struct OpcionesFalla {
    std::string tipo = "trifasica";  // trifasica | lg | ll | llg
    double zf = 0.0;                 // impedancia de falla [pu]
    double xGen = 0.2;               // reactancia de secuencia positiva/negativa
    double x2Gen = -1.0;             // < 0: igual a xGen
    double x0Gen = 0.05;             // reactancia de secuencia cero
    double z0Factor = 3.0;           // Z0 / Z1 de las lineas
    double baseKv = 0.0;             // tension base [kV] para corrientes en amperios
};

const char* nombreTipoFalla(const std::string& tipo);

// prefalla: tensiones complejas [pu] de las barras antes de la falla (flujo).
ResultadoFalla calcularFalla(const Sistema& sis,
                             const std::vector<std::complex<double>>& prefalla,
                             int barraId,
                             const OpcionesFalla& op);

}  // namespace motor
