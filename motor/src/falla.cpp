#include "motor/falla.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace motor {

namespace {

MatrizCompleja ybusSecuencia(const Sistema& sis, int sec, const OpcionesFalla& op) {
    const int n = sis.n();
    MatrizCompleja Y(n, std::vector<std::complex<double>>(n, {0.0, 0.0}));
    const double factor = (sec == 0) ? op.z0Factor : 1.0;
    for (const Linea& ln : sis.lineas) {
        const int i = sis.indice(ln.desde);
        const int j = sis.indice(ln.hacia);
        if (i < 0 || j < 0) {
            throw std::runtime_error("Linea con barra inexistente: " +
                                     std::to_string(ln.desde) + "-" + std::to_string(ln.hacia));
        }
        const std::complex<double> z(ln.r * factor, ln.x * factor);
        if (std::abs(z) < 1e-12) {
            throw std::runtime_error("Rama con impedancia nula en la red de secuencia.");
        }
        const std::complex<double> y = 1.0 / z;
        if (sec == 0) {
            // Sin capacitancia ni taps en secuencia cero (linea simple a tierra).
            Y[i][i] += y;
            Y[j][j] += y;
            Y[i][j] -= y;
            Y[j][i] -= y;
            continue;
        }
        std::complex<double> t = ln.tapComplejo();
        if (sec == 2) t = std::conj(t);
        const double t2 = std::norm(t);
        if (t2 < 1e-12) throw std::runtime_error("Tap nulo en una rama.");
        const std::complex<double> ysh(0.0, ln.b / 2.0);
        Y[i][i] += (y + ysh) / t2;
        Y[i][j] -= y / std::conj(t);
        Y[j][i] -= y / t;
        Y[j][j] += y + ysh;
    }
    for (int k = 0; k < n; ++k) {
        const Barra& b = sis.barras[k];
        if (sec != 0 && (b.gs != 0.0 || b.bs != 0.0)) {
            Y[k][k] += std::complex<double>(b.gs, b.bs);
        }
        if (b.tipo != "pv" && b.tipo != "slack") continue;
        double xg = op.xGen;
        if (sec == 2) xg = (op.x2Gen < 0.0) ? op.xGen : op.x2Gen;
        else if (sec == 0) xg = op.x0Gen;
        if (xg < 0.0) throw std::runtime_error("La reactancia de la maquina no puede ser negativa.");
        if (xg > 0.0) Y[k][k] += 1.0 / std::complex<double>(0.0, xg);
    }
    return Y;
}

MatrizCompleja invertir(const MatrizCompleja& A, const std::string& secuencia) {
    return invertirMatrizCompleja(
        A,
        "admitancias de secuencia " + secuencia +
            ". Revisa que exista un generador con camino a tierra");
}

}  // namespace

const char* nombreTipoFalla(const std::string& tipo) {
    if (tipo == "trifasica") return "Trifasica (3F-G)";
    if (tipo == "lg") return "Una fase a tierra (1F-G)";
    if (tipo == "ll") return "Entre dos fases (F-F)";
    if (tipo == "llg") return "Dos fases a tierra (F-F-G)";
    return "";
}

double ResultadoFalla::corrienteMaxPu() const {
    return std::max({std::abs(ia), std::abs(ib), std::abs(ic)});
}

ResultadoFalla calcularFalla(const Sistema& sis,
                             const std::vector<std::complex<double>>& prefalla,
                             int barraId,
                             const OpcionesFalla& op) {
    if (nombreTipoFalla(op.tipo)[0] == '\0') {
        throw std::runtime_error("Tipo de falla desconocido: " + op.tipo);
    }
    if (op.zf < 0.0) throw std::runtime_error("La impedancia de falla no puede ser negativa.");
    const int k = sis.indice(barraId);
    if (k < 0) throw std::runtime_error("La barra de falla no existe en el sistema.");
    const int n = sis.n();
    if (static_cast<int>(prefalla.size()) != n) {
        throw std::runtime_error("Faltan las tensiones previas a la falla.");
    }

    const MatrizCompleja Y1 = ybusSecuencia(sis, 1, op);
    const MatrizCompleja Y2 = ybusSecuencia(sis, 2, op);
    const MatrizCompleja Y0 = ybusSecuencia(sis, 0, op);
    const MatrizCompleja Z1 = invertir(Y1, "positiva");
    const MatrizCompleja Z2 = invertir(Y2, "negativa");
    const MatrizCompleja Z0 = invertir(Y0, "cero");

    ResultadoFalla r;
    r.yBus1 = Y1;
    r.yBus2 = Y2;
    r.yBus0 = Y0;
    r.zBus1 = Z1;
    r.zBus2 = Z2;
    r.zBus0 = Z0;
    r.tipo = op.tipo;
    r.nombreTipo = nombreTipoFalla(op.tipo);
    r.barra = k;
    r.barraId = barraId;
    r.zf = op.zf;
    r.vPrefalla = prefalla[k];
    r.z1 = Z1[k][k];
    r.z2 = Z2[k][k];
    r.z0 = Z0[k][k];

    const std::complex<double> E = r.vPrefalla;
    const std::complex<double> Zf(op.zf, 0.0);
    if (op.tipo == "trifasica") {
        r.i1 = E / (r.z1 + Zf);
        r.i2 = 0.0;
        r.i0 = 0.0;
    } else if (op.tipo == "lg") {
        r.i1 = E / (r.z1 + r.z2 + r.z0 + 3.0 * Zf);
        r.i2 = r.i1;
        r.i0 = r.i1;
    } else if (op.tipo == "ll") {
        r.i1 = E / (r.z1 + r.z2 + Zf);
        r.i2 = -r.i1;
        r.i0 = 0.0;
    } else {  // llg
        const std::complex<double> z0t = r.z0 + 3.0 * Zf;
        const std::complex<double> den = r.z1 + r.z2 * z0t / (r.z2 + z0t);
        r.i1 = E / den;
        r.i2 = -r.i1 * z0t / (r.z2 + z0t);
        r.i0 = -r.i1 * r.z2 / (r.z2 + z0t);
    }

    const std::complex<double> a(-0.5, 0.866025403784);
    const std::complex<double> a2(-0.5, -0.866025403784);
    r.ia = r.i0 + r.i1 + r.i2;
    r.ib = r.i0 + a2 * r.i1 + a * r.i2;
    r.ic = r.i0 + a * r.i1 + a2 * r.i2;

    r.v1.resize(n);
    r.v2.resize(n);
    r.v0.resize(n);
    r.va.resize(n);
    r.vb.resize(n);
    r.vc.resize(n);
    r.sccMva.resize(n);
    for (int i = 0; i < n; ++i) {
        r.v1[i] = prefalla[i] - Z1[i][k] * r.i1;
        r.v2[i] = -Z2[i][k] * r.i2;
        r.v0[i] = -Z0[i][k] * r.i0;
        r.va[i] = r.v1[i] + r.v2[i] + r.v0[i];
        r.vb[i] = a2 * r.v1[i] + a * r.v2[i] + r.v0[i];
        r.vc[i] = a * r.v1[i] + a2 * r.v2[i] + r.v0[i];
        r.sccMva[i] = sis.baseMva / std::abs(Z1[i][i]);
    }
    return r;
}

}  // namespace motor
