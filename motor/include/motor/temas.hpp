// Calculos de los temas de repaso: linea de transmision, Zbus, por unidad y
// transformadores con taps. Se apoyan en el modelo y el flujo de potencia.
#pragma once

#include <complex>
#include <string>
#include <vector>

#include "motor/modelo.hpp"
#include "motor/ybus.hpp"

namespace motor {

// ---------------------------------------------------------------- Linea ----
struct OpcionesLinea {
    std::string modelo = "pi_nominal";  // corta | pi_nominal | larga_exacta
    double frecuencia = 60.0;           // Hz
    double longitudKm = 200.0;
    double rOhmKm = 0.032;              // ohm/km
    double xOhmKm = 0.35;               // ohm/km
    double bSiemensKm = 4.2e-6;         // susceptancia capacitiva [S/km]
    double vrKv = 327.75;               // tension de linea en recepcion [kV]
    double pMw = 700.0;                 // potencia activa recibida [MW]
    double qMvar = -99.7446;            // reactiva recibida (+ atraso, - adelanto) [MVAr]
};

struct ResultadoLinea {
    std::string modelo;
    bool larga = false;
    double frecuencia = 0.0, longitudKm = 0.0;
    double rOhmKm = 0.0, xOhmKm = 0.0, bSiemensKm = 0.0;
    double vrKv = 0.0, pMw = 0.0, qMvar = 0.0;

    std::complex<double> zKm, yKm;      // por km
    std::complex<double> zTotal, yTotal;
    std::complex<double> A, B, C, D;    // B [ohm], C [S]
    std::complex<double> vrFaseKv, srMva, irKva;
    std::complex<double> vsFaseKv, isKva, ssMva;

    double vsLlKv = 0.0, vsAngGrados = 0.0;
    double vr0LlKv = 0.0, regulacionPct = 0.0, eficienciaPct = 0.0;
    double perdidasMw = 0.0, silMw = 0.0;
    double zcOhm = 0.0, gammaReal = 0.0, gammaImag = 0.0, theta = 0.0;
};

ResultadoLinea calcularLineaTransmision(const OpcionesLinea& op);

// ----------------------------------------------------------------- Zbus ----
struct ModificacionZbus {
    int tipo = 1;           // 1: barra nueva a tierra, 2: barra nueva desde j,
                            // 3: rama de j a tierra, 4: rama entre i y j
    double r = 0.0, x = 0.0;
    int i = 0, j = 0;       // indices 1-based de barras ya existentes
};

struct PasoZbus {
    int numero = 0;
    int tipo = 0;
    int i = 0, j = 0;
    std::complex<double> zb;
    MatrizCompleja zbus;
};

std::vector<PasoZbus> construirZbus(const std::vector<ModificacionZbus>& mods);

// ---------------------------------------------------------- Por unidad ----
struct OpcionesPorUnidad {
    double sBase = 100.0, vBase1 = 220.0, vBase2 = 66.0;  // sistema [MVA, kV]
    double sNom = 60.0, vNom1 = 220.0, vNom2 = 66.0;      // trafo [MVA, kV]
    double zPct = 10.0;                                   // Z% en base propia
    double tapPct = 5.0;                                  // posicion del tap [%]
    double v1Pu = 1.0;                                    // |V| en la barra 1
    double pMw = 50.0, qMvar = 20.0;                      // carga en barra 2 [MW, MVAr]
};

struct ResultadoPorUnidad {
    double zBase1 = 0.0, zBase2 = 0.0, iBase1 = 0.0, iBase2 = 0.0;
    double zPuPropio = 0.0, zPuSistema = 0.0;
    double ratioNominal = 0.0, ratioBase = 0.0, ratioConTap = 0.0, tapPu = 1.0;
    double pPu = 0.0, qPu = 0.0;

    bool convergio = false;
    int iteraciones = 0;
    std::vector<double> vmConTap, vaConTap, vmSinTap, vaSinTap;
    double v2KvConTap = 0.0, v2KvSinTap = 0.0;
    std::complex<double> s12Mva;  // potencia que entra al trafo desde la barra 1
};

ResultadoPorUnidad calcularPorUnidad(const OpcionesPorUnidad& op);

}  // namespace motor
