#include "motor/temas.hpp"

#include <cmath>
#include <complex>
#include <stdexcept>

#include "motor/flujo_potencia.hpp"
#include "motor/linalg.hpp"

namespace motor {

ResultadoLinea calcularLineaTransmision(const OpcionesLinea& op) {
    if (op.modelo != "corta" && op.modelo != "pi_nominal" && op.modelo != "larga_exacta") {
        throw std::runtime_error("Modelo de linea desconocido: " + op.modelo);
    }
    if (op.frecuencia <= 0.0) throw std::runtime_error("La frecuencia debe ser positiva.");
    if (op.longitudKm <= 0.0) throw std::runtime_error("La longitud debe ser positiva.");
    if (op.vrKv <= 0.0) throw std::runtime_error("La tension de recepcion debe ser positiva.");
    if (op.rOhmKm < 0.0 || op.xOhmKm < 0.0 || op.bSiemensKm < 0.0) {
        throw std::runtime_error("R, X y B deben ser no negativos.");
    }
    if (op.rOhmKm == 0.0 && op.xOhmKm == 0.0) {
        throw std::runtime_error("La linea necesita R o X distintos de cero.");
    }
    if (op.modelo == "larga_exacta" && op.bSiemensKm <= 0.0) {
        throw std::runtime_error("La linea larga necesita una susceptancia capacitiva B > 0.");
    }

    ResultadoLinea r;
    r.modelo = op.modelo;
    r.larga = (op.modelo == "larga_exacta");
    r.frecuencia = op.frecuencia;
    r.longitudKm = op.longitudKm;
    r.rOhmKm = op.rOhmKm;
    r.xOhmKm = op.xOhmKm;
    r.bSiemensKm = op.bSiemensKm;
    r.vrKv = op.vrKv;
    r.pMw = op.pMw;
    r.qMvar = op.qMvar;

    const std::complex<double> zKm(op.rOhmKm, op.xOhmKm);
    const std::complex<double> yKm(0.0, op.bSiemensKm);
    r.zKm = zKm;
    r.yKm = yKm;
    r.zTotal = zKm * op.longitudKm;
    r.yTotal = (op.modelo == "corta") ? std::complex<double>(0.0, 0.0)
                                      : yKm * op.longitudKm;

    if (op.modelo == "corta") {
        r.A = 1.0;
        r.B = r.zTotal;
        r.C = 0.0;
        r.D = 1.0;
    } else if (op.modelo == "pi_nominal") {
        const std::complex<double> Z = r.zTotal;
        const std::complex<double> Y = r.yTotal;
        r.A = 1.0 + Z * Y / 2.0;
        r.D = r.A;
        r.B = Z;
        r.C = Y * (1.0 + Z * Y / 4.0);
    } else {
        // Modelo distribuido (linea larga): A = D = cosh(gamma*L),
        // B = Zc*sinh(gamma*L), C = sinh(gamma*L)/Zc.
        if (std::abs(yKm) < 1e-18) {
            throw std::runtime_error("La linea larga necesita una admitancia capacitiva > 0.");
        }
        const std::complex<double> gamma = std::sqrt(zKm * yKm);
        const std::complex<double> zc = std::sqrt(zKm / yKm);
        const std::complex<double> theta = gamma * op.longitudKm;
        r.gammaReal = gamma.real();
        r.gammaImag = gamma.imag();
        r.theta = theta.real() == 0.0 ? std::imag(theta) : std::abs(theta);
        r.zcOhm = std::abs(zc);
        r.A = std::cosh(theta);
        r.D = r.A;
        r.B = zc * std::sinh(theta);
        r.C = std::sinh(theta) / zc;
        r.silMw = op.vrKv * op.vrKv / std::abs(zc);
    }

    r.vrFaseKv = std::complex<double>(op.vrKv / std::sqrt(3.0), 0.0);
    r.srMva = std::complex<double>(op.pMw, op.qMvar);
    // S = 3 * V_fase * I*  ->  I = conj(S / (3 V_fase))
    r.irKva = std::conj(r.srMva / (3.0 * r.vrFaseKv));
    r.vsFaseKv = r.A * r.vrFaseKv + r.B * r.irKva;
    r.isKva = r.C * r.vrFaseKv + r.D * r.irKva;
    r.ssMva = 3.0 * r.vsFaseKv * std::conj(r.isKva);

    r.vsLlKv = std::sqrt(3.0) * std::abs(r.vsFaseKv);
    r.vsAngGrados = radianesAGrados(std::arg(r.vsFaseKv));
    r.vr0LlKv = r.vsLlKv / std::abs(r.A);
    r.regulacionPct = 100.0 * (r.vr0LlKv - op.vrKv) / op.vrKv;
    r.perdidasMw = r.ssMva.real() - op.pMw;
    r.eficienciaPct = (r.ssMva.real() != 0.0) ? 100.0 * op.pMw / r.ssMva.real() : 0.0;
    return r;
}

std::vector<PasoZbus> construirZbus(const std::vector<ModificacionZbus>& mods) {
    MatrizCompleja Z;  // empieza vacia (solo la barra de referencia)
    std::vector<PasoZbus> pasos;
    int numero = 0;
    for (const ModificacionZbus& m : mods) {
        ++numero;
        const int n = static_cast<int>(Z.size());
        const std::complex<double> zb(m.r, m.x);
        if (m.tipo < 1 || m.tipo > 4) {
            throw std::runtime_error("El tipo de modificacion Zbus debe ser 1, 2, 3 o 4.");
        }
        if (std::abs(zb) < 1e-12) {
            throw std::runtime_error("La impedancia de la rama Zbus no puede ser cero.");
        }
        PasoZbus paso;
        paso.numero = numero;
        paso.tipo = m.tipo;
        paso.i = m.i;
        paso.j = m.j;
        paso.zb = zb;

        if (m.tipo == 1) {
            MatrizCompleja Znew(n + 1, std::vector<std::complex<double>>(n + 1, {0.0, 0.0}));
            for (int a = 0; a < n; ++a)
                for (int b = 0; b < n; ++b) Znew[a][b] = Z[a][b];
            Znew[n][n] = zb;
            Z = Znew;
        } else if (m.tipo == 2) {
            if (m.j < 1 || m.j > n) {
                throw std::runtime_error(
                    "El paso " + std::to_string(numero) +
                    " (tipo 2) necesita una barra j existente.");
            }
            const int jj = m.j - 1;
            MatrizCompleja Znew(n + 1, std::vector<std::complex<double>>(n + 1, {0.0, 0.0}));
            for (int a = 0; a < n; ++a) {
                for (int b = 0; b < n; ++b) Znew[a][b] = Z[a][b];
                Znew[a][n] = Z[a][jj];
                Znew[n][a] = Z[jj][a];
            }
            Znew[n][n] = Z[jj][jj] + zb;
            Z = Znew;
        } else if (m.tipo == 3) {
            if (m.j < 1 || m.j > n) {
                throw std::runtime_error(
                    "El paso " + std::to_string(numero) +
                    " (tipo 3) necesita una barra j existente.");
            }
            const int jj = m.j - 1;
            const std::complex<double> den = Z[jj][jj] + zb;
            if (std::abs(den) < 1e-15) {
                throw std::runtime_error(
                    "El paso " + std::to_string(numero) + " (tipo 3) produce una red singular.");
            }
            MatrizCompleja Znew = Z;
            for (int a = 0; a < n; ++a)
                for (int b = 0; b < n; ++b)
                    Znew[a][b] -= Z[a][jj] * Z[jj][b] / den;
            Z = Znew;
        } else {  // tipo 4
            if (m.i < 1 || m.i > n || m.j < 1 || m.j > n || m.i == m.j) {
                throw std::runtime_error(
                    "El paso " + std::to_string(numero) +
                    " (tipo 4) necesita dos barras i y j distintas y existentes.");
            }
            const int ii = m.i - 1;
            const int jj = m.j - 1;
            const std::complex<double> den = Z[ii][ii] + Z[jj][jj] - 2.0 * Z[ii][jj] + zb;
            if (std::abs(den) < 1e-15) {
                throw std::runtime_error(
                    "El paso " + std::to_string(numero) + " (tipo 4) produce una red singular.");
            }
            MatrizCompleja Znew = Z;
            for (int a = 0; a < n; ++a)
                for (int b = 0; b < n; ++b)
                    Znew[a][b] -= (Z[a][ii] - Z[a][jj]) * (Z[ii][b] - Z[jj][b]) / den;
            Z = Znew;
        }
        paso.zbus = Z;
        pasos.push_back(paso);
    }
    return pasos;
}

ResultadoPorUnidad calcularPorUnidad(const OpcionesPorUnidad& op) {
    if (op.sBase <= 0.0 || op.vBase1 <= 0.0 || op.vBase2 <= 0.0) {
        throw std::runtime_error("Las bases del sistema deben ser positivas.");
    }
    if (op.sNom <= 0.0 || op.vNom1 <= 0.0 || op.vNom2 <= 0.0) {
        throw std::runtime_error("Los datos nominales del transformador deben ser positivos.");
    }
    if (op.zPct <= 0.0) {
        throw std::runtime_error("La reactancia Z% del transformador debe ser positiva.");
    }
    if (op.v1Pu <= 0.0) throw std::runtime_error("La tension |V1| debe ser positiva.");

    ResultadoPorUnidad r;
    r.zBase1 = op.vBase1 * op.vBase1 / op.sBase;
    r.zBase2 = op.vBase2 * op.vBase2 / op.sBase;
    r.iBase1 = op.sBase * 1000.0 / (std::sqrt(3.0) * op.vBase1);
    r.iBase2 = op.sBase * 1000.0 / (std::sqrt(3.0) * op.vBase2);
    r.zPuPropio = op.zPct / 100.0;
    r.zPuSistema = r.zPuPropio * (op.sBase / op.sNom) *
                   (op.vNom1 / op.vBase1) * (op.vNom1 / op.vBase1);
    r.ratioNominal = op.vNom1 / op.vNom2;
    r.ratioBase = op.vBase1 / op.vBase2;
    r.ratioConTap = (op.vNom1 * (1.0 + op.tapPct / 100.0)) / op.vNom2;
    r.tapPu = r.ratioConTap / r.ratioBase;
    r.pPu = op.pMw / op.sBase;
    r.qPu = op.qMvar / op.sBase;

    auto resolver = [&](double tap) {
        Sistema sis;
        sis.nombre = "Transformador con tap";
        sis.baseMva = op.sBase;
        Barra b1;
        b1.id = 1;
        b1.tipo = "slack";
        b1.vm = op.v1Pu;
        b1.va = 0.0;
        Barra b2;
        b2.id = 2;
        b2.tipo = "pq";
        b2.vm = 1.0;
        b2.va = 0.0;
        b2.pd = r.pPu;
        b2.qd = r.qPu;
        Linea ln;
        ln.desde = 1;
        ln.hacia = 2;
        ln.r = 0.0;
        ln.x = r.zPuSistema;
        ln.b = 0.0;
        ln.tap = tap;
        ln.shift = 0.0;
        sis.barras = {b1, b2};
        sis.lineas = {ln};
        return std::pair<Sistema, ResultadoFlujo>{sis, newtonRaphson(sis, 1e-10, 50)};
    };

    auto conTap = resolver(r.tapPu);
    if (!conTap.second.convergio) {
        throw std::runtime_error("El flujo con el transformador y su tap no convergio.");
    }
    auto sinTap = resolver(1.0);
    if (!sinTap.second.convergio) {
        throw std::runtime_error("El flujo del transformador sin tap no convergio.");
    }

    r.convergio = conTap.second.convergio;
    r.iteraciones = conTap.second.iteraciones;
    r.vmConTap = conTap.second.vm;
    r.vaConTap = conTap.second.vaRad;
    r.vmSinTap = sinTap.second.vm;
    r.vaSinTap = sinTap.second.vaRad;
    r.v2KvConTap = r.vmConTap[1] * op.vBase2;
    r.v2KvSinTap = r.vmSinTap[1] * op.vBase2;

    const std::complex<double> V1 = std::polar(r.vmConTap[0], r.vaConTap[0]);
    const std::complex<double> V2 = std::polar(r.vmConTap[1], r.vaConTap[1]);
    const std::complex<double> y = 1.0 / std::complex<double>(0.0, r.zPuSistema);
    const std::complex<double> t(r.tapPu, 0.0);
    const std::complex<double> I1 = (y / (t * t)) * V1 - (y / t) * V2;
    r.s12Mva = V1 * std::conj(I1) * op.sBase;
    return r;
}

}  // namespace motor
