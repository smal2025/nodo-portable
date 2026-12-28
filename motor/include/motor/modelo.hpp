// Modelo de datos de un sistema de potencia (pu).
// Basado en el modelo de datos del programa Python (nucleo/modelo.py) y en los
// tipos de barra/rama de PSP-UFU (Bus, Line, Transformer).
#pragma once

#include <cmath>
#include <complex>
#include <string>
#include <vector>

namespace motor {

constexpr double PI = 3.14159265358979323846;

inline double gradosARadianes(double g) { return g * PI / 180.0; }
inline double radianesAGrados(double r) { return r * 180.0 / PI; }

struct Barra {
    int id = 0;
    std::string tipo = "pq";  // pq | motor | pv | slack
    double vm = 1.0;          // magnitud de tension [pu]
    double va = 0.0;          // angulo [grados]
    double pd = 0.0, qd = 0.0;  // demanda [pu]
    double pg = 0.0, qg = 0.0;  // generacion [pu]
    double qmin = -999.0, qmax = 999.0;
    double gs = 0.0, bs = 0.0;  // admitancia shunt [pu]

    // 0 = PQ, 1 = PV, 2 = slack. El motor se trata como PQ.
    int tipoNum() const {
        if (tipo == "slack") return 2;
        if (tipo == "pv") return 1;
        return 0;
    }
    std::string tipoEtiqueta() const {
        if (tipo == "slack") return "Slack";
        if (tipo == "pv") return "PV";
        if (tipo == "motor") return "Motor (PQ)";
        return "PQ";
    }
    double pspec() const { return pg - pd; }
    double qspec() const { return qg - qd; }
};

struct Linea {
    int desde = 0, hacia = 0;
    double r = 0.0, x = 0.01, b = 0.0;  // serie y carga total [pu]
    double tap = 1.0, shift = 0.0;      // transformador: relacion y desfase [grados]

    std::complex<double> y() const { return 1.0 / std::complex<double>(r, x); }
    std::complex<double> tapComplejo() const {
        double a = gradosARadianes(shift);
        return tap * std::complex<double>(std::cos(a), std::sin(a));
    }
};

struct Sistema {
    std::string nombre;
    double baseMva = 100.0;
    std::vector<Barra> barras;
    std::vector<Linea> lineas;

    int n() const { return static_cast<int>(barras.size()); }
    int indice(int id) const {
        for (size_t i = 0; i < barras.size(); ++i) {
            if (barras[i].id == id) return static_cast<int>(i);
        }
        return -1;
    }
};

}  // namespace motor
