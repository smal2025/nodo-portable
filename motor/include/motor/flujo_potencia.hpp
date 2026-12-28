// Flujo de potencia con traza paso a paso.
// El algoritmo de Newton-Raphson sigue el mismo planteamiento que
// PowerFlow::RunNewtonRaphson de PSP-UFU y que nucleo/flujo_potencia.py.
#pragma once

#include <string>
#include <vector>

#include "motor/modelo.hpp"

namespace motor {

struct IteracionNR {
    int numero = 0;
    double error = 0.0;                 // max |desajuste| al inicio de la iteracion
    std::vector<double> dP;             // desajustes de P en barras PV+PQ [pu]
    std::vector<double> dQ;             // desajustes de Q en barras PQ [pu]
    std::vector<std::vector<double>> jacobiano;  // Jacobiano reducido
    std::vector<double> dx;
    std::vector<double> vm, vaGrados;   // estado despues de actualizar
    std::vector<double> P, Q;           // potencias calculadas en el nuevo estado
};

struct IteracionGS {
    int numero = 0;
    double error = 0.0;                 // max |desajuste| al final de la iteracion
    std::vector<double> vm, vaGrados;   // estado al final de la iteracion
};

struct IteracionDesacoplado {
    int numero = 0;
    double error = 0.0;                 // max |desajuste normalizado| al inicio
    std::vector<double> dP, dQ;         // desajustes normalizados (dP/|V|, dQ/|V|)
    std::vector<double> dVa, dVm;       // correcciones (rad y relativa)
    std::vector<double> vm, vaGrados;   // estado despues de actualizar
};

struct ResultadoFlujo {
    std::string metodo;
    bool convergio = false;
    int iteraciones = 0;
    double error = 0.0;
    std::vector<double> vm, vaRad, P, Q;  // estado final
    std::vector<double> ps, qs;           // potencias especificadas
    std::vector<int> slack, pv, pq, pvpq; // indices 0..n-1
    std::vector<std::string> variables;   // nombres de las incognitas del Jacobiano
    std::vector<IteracionNR> traza;
    std::vector<IteracionGS> trazaGS;
    std::vector<IteracionDesacoplado> trazaDes;
    std::vector<std::vector<double>> matrizB;  // flujo DC
    std::vector<double> thetaGrados;          // flujo DC
};

ResultadoFlujo newtonRaphson(const Sistema& sis, double tol = 1e-10, int maxIter = 50);
ResultadoFlujo gaussSeidel(const Sistema& sis, double tol = 1e-8, int maxIter = 2000);
ResultadoFlujo desacopladoRapido(const Sistema& sis, double tol = 1e-10, int maxIter = 100);
ResultadoFlujo flujoDC(const Sistema& sis);

}  // namespace motor
