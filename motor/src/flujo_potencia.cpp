#include "motor/flujo_potencia.hpp"

#include <algorithm>
#include <cmath>
#include <complex>
#include <limits>
#include <stdexcept>

#include "motor/linalg.hpp"
#include "motor/ybus.hpp"

namespace motor {

namespace {

struct Potencias {
    std::vector<double> P, Q;
};

Potencias calcularPotencias(const MatrizCompleja& Y, const std::vector<double>& vm,
                            const std::vector<double>& va) {
    const int n = static_cast<int>(vm.size());
    std::vector<std::complex<double>> V(n);
    for (int i = 0; i < n; ++i) V[i] = std::polar(vm[i], va[i]);
    Potencias r;
    r.P.assign(n, 0.0);
    r.Q.assign(n, 0.0);
    for (int i = 0; i < n; ++i) {
        std::complex<double> I(0.0, 0.0);
        for (int j = 0; j < n; ++j) I += Y[i][j] * V[j];
        const std::complex<double> S = V[i] * std::conj(I);
        r.P[i] = S.real();
        r.Q[i] = S.imag();
    }
    return r;
}

void clasificarBarras(const Sistema& sis, ResultadoFlujo& res) {
    const int n = sis.n();
    res.ps.resize(n);
    res.qs.resize(n);
    for (int i = 0; i < n; ++i) {
        const Barra& b = sis.barras[i];
        res.ps[i] = b.pspec();
        res.qs[i] = b.qspec();
        const int t = b.tipoNum();
        if (t == 2) res.slack.push_back(i);
        else if (t == 1) res.pv.push_back(i);
        else res.pq.push_back(i);
        if (t != 2) res.pvpq.push_back(i);
    }
}

std::vector<double> angulosEnGrados(const std::vector<double>& va) {
    std::vector<double> out(va.size());
    for (size_t i = 0; i < va.size(); ++i) out[i] = radianesAGrados(va[i]);
    return out;
}

}  // namespace

ResultadoFlujo newtonRaphson(const Sistema& sis, double tol, int maxIter) {
    const int n = sis.n();
    if (n == 0) throw std::runtime_error("El sistema no tiene barras.");

    ResultadoFlujo res;
    res.metodo = "Newton-Raphson";
    clasificarBarras(sis, res);
    if (res.slack.empty()) throw std::runtime_error("Newton-Raphson necesita una barra slack.");

    for (int i : res.pvpq) res.variables.push_back("\u03b8" + std::to_string(sis.barras[i].id));
    for (int i : res.pq) res.variables.push_back("|V|" + std::to_string(sis.barras[i].id));

    const MatrizCompleja Y = construirYbus(sis, true);

    std::vector<double> vm(n), va(n);
    for (int i = 0; i < n; ++i) {
        vm[i] = sis.barras[i].vm;
        va[i] = gradosARadianes(sis.barras[i].va);
    }

    const int na = static_cast<int>(res.pvpq.size());
    const int nv = static_cast<int>(res.pq.size());
    res.convergio = false;
    res.error = std::numeric_limits<double>::infinity();

    for (int it = 1; it <= maxIter; ++it) {
        for (int i = 0; i < n; ++i) {
            if (!std::isfinite(vm[i]) || !std::isfinite(va[i]) || vm[i] <= 0.0) {
                throw std::runtime_error("Tension no valida durante la iteracion.");
            }
        }
        const Potencias pot = calcularPotencias(Y, vm, va);

        IteracionNR paso;
        paso.numero = it;
        for (int i : res.pvpq) paso.dP.push_back(res.ps[i] - pot.P[i]);
        for (int i : res.pq) paso.dQ.push_back(res.qs[i] - pot.Q[i]);

        double error = 0.0;
        for (double v : paso.dP) error = std::max(error, std::abs(v));
        for (double v : paso.dQ) error = std::max(error, std::abs(v));
        paso.error = error;
        res.error = error;
        res.iteraciones = it;

        if (error < tol) {
            res.convergio = true;
            paso.P = pot.P;
            paso.Q = pot.Q;
            paso.vm = vm;
            paso.vaGrados = angulosEnGrados(va);
            res.traza.push_back(paso);
            break;
        }
        if (it == maxIter) break;

        // Jacobiano reducido: filas/columnas = angulos PV+PQ y luego |V| PQ.
        const int m = na + nv;
        MatrizReal J(m, std::vector<double>(m, 0.0));
        auto H = [&](int i, int j) {
            if (i == j) return -pot.Q[i] - Y[i][i].imag() * vm[i] * vm[i];
            const double th = va[i] - va[j];
            return vm[i] * vm[j] * (Y[i][j].real() * std::sin(th) - Y[i][j].imag() * std::cos(th));
        };
        auto N = [&](int i, int j) {
            if (i == j) return pot.P[i] / vm[i] + Y[i][i].real() * vm[i];
            const double th = va[i] - va[j];
            return vm[i] * (Y[i][j].real() * std::cos(th) + Y[i][j].imag() * std::sin(th));
        };
        auto M = [&](int i, int j) {
            if (i == j) return pot.P[i] - Y[i][i].real() * vm[i] * vm[i];
            const double th = va[i] - va[j];
            return -vm[i] * vm[j] * (Y[i][j].real() * std::cos(th) + Y[i][j].imag() * std::sin(th));
        };
        auto L = [&](int i, int j) {
            if (i == j) return pot.Q[i] / vm[i] - Y[i][i].imag() * vm[i];
            const double th = va[i] - va[j];
            return vm[i] * (Y[i][j].real() * std::sin(th) - Y[i][j].imag() * std::cos(th));
        };

        for (int a = 0; a < na; ++a) {
            for (int b = 0; b < na; ++b) J[a][b] = H(res.pvpq[a], res.pvpq[b]);
            for (int b = 0; b < nv; ++b) J[a][na + b] = N(res.pvpq[a], res.pq[b]);
        }
        for (int a = 0; a < nv; ++a) {
            for (int b = 0; b < na; ++b) J[na + a][b] = M(res.pq[a], res.pvpq[b]);
            for (int b = 0; b < nv; ++b) J[na + a][na + b] = L(res.pq[a], res.pq[b]);
        }

        std::vector<double> rhs;
        rhs.reserve(m);
        rhs.insert(rhs.end(), paso.dP.begin(), paso.dP.end());
        rhs.insert(rhs.end(), paso.dQ.begin(), paso.dQ.end());

        const std::vector<double> dx = resolverSistema(J, rhs);
        for (int a = 0; a < na; ++a) va[res.pvpq[a]] += dx[a];
        for (int a = 0; a < nv; ++a) vm[res.pq[a]] += dx[na + a];

        paso.jacobiano = J;
        paso.dx = dx;
        paso.vm = vm;
        paso.vaGrados = angulosEnGrados(va);
        const Potencias potNuevas = calcularPotencias(Y, vm, va);
        paso.P = potNuevas.P;
        paso.Q = potNuevas.Q;
        res.traza.push_back(paso);
    }

    const Potencias potFinal = calcularPotencias(Y, vm, va);
    res.vm = vm;
    res.vaRad = va;
    res.P = potFinal.P;
    res.Q = potFinal.Q;
    return res;
}

ResultadoFlujo gaussSeidel(const Sistema& sis, double tol, int maxIter) {
    const int n = sis.n();
    if (n == 0) throw std::runtime_error("El sistema no tiene barras.");

    ResultadoFlujo res;
    res.metodo = "Gauss-Seidel";
    clasificarBarras(sis, res);
    if (res.slack.empty()) throw std::runtime_error("Gauss-Seidel necesita una barra slack.");

    const MatrizCompleja Y = construirYbus(sis, true);
    std::vector<double> vm(n), va(n);
    std::vector<std::complex<double>> V(n);
    for (int i = 0; i < n; ++i) {
        vm[i] = sis.barras[i].vm;
        va[i] = gradosARadianes(sis.barras[i].va);
        V[i] = std::polar(vm[i], va[i]);
    }
    std::vector<bool> esPQ(n, false);
    for (int i : res.pq) esPQ[i] = true;

    res.convergio = false;
    res.error = std::numeric_limits<double>::infinity();

    for (int it = 1; it <= maxIter; ++it) {
        for (int i : res.pvpq) {
            std::complex<double> suma(0.0, 0.0);
            for (int j = 0; j < n; ++j) {
                if (j != i) suma += Y[i][j] * V[j];
            }
            std::complex<double> S;
            if (esPQ[i]) {
                S = std::complex<double>(res.ps[i], res.qs[i]);
            } else {
                const std::complex<double> Ii = Y[i][i] * V[i] + suma;
                const double qCalc = (V[i] * std::conj(Ii)).imag();
                S = std::complex<double>(res.ps[i], qCalc);
            }
            std::complex<double> Vnuevo = (std::conj(S) / std::conj(V[i]) - suma) / Y[i][i];
            if (!esPQ[i]) {
                const double mag = std::abs(Vnuevo);
                if (mag < 1e-14) throw std::runtime_error("Tension nula en una barra PV.");
                Vnuevo = vm[i] * Vnuevo / mag;
            }
            V[i] = Vnuevo;
        }
        for (int i = 0; i < n; ++i) {
            vm[i] = std::abs(V[i]);
            va[i] = std::arg(V[i]);
        }
        const Potencias pot = calcularPotencias(Y, vm, va);
        double error = 0.0;
        for (int i : res.pvpq) error = std::max(error, std::abs(res.ps[i] - pot.P[i]));
        for (int i : res.pq) error = std::max(error, std::abs(res.qs[i] - pot.Q[i]));
        res.error = error;
        res.iteraciones = it;

        const bool termina = error < tol || it == maxIter;
        if (it <= 25 || termina) {
            IteracionGS paso;
            paso.numero = it;
            paso.error = error;
            paso.vm = vm;
            paso.vaGrados = angulosEnGrados(va);
            res.trazaGS.push_back(paso);
        }
        if (error < tol) {
            res.convergio = true;
            break;
        }
    }

    const Potencias potFinal = calcularPotencias(Y, vm, va);
    res.vm = vm;
    res.vaRad = va;
    res.P = potFinal.P;
    res.Q = potFinal.Q;
    return res;
}

ResultadoFlujo desacopladoRapido(const Sistema& sis, double tol, int maxIter) {
    const int n = sis.n();
    if (n == 0) throw std::runtime_error("El sistema no tiene barras.");

    ResultadoFlujo res;
    res.metodo = "Desacoplado rapido (XB)";
    clasificarBarras(sis, res);
    if (res.slack.empty()) throw std::runtime_error("El desacoplado rapido necesita una barra slack.");

    for (int i : res.pvpq) res.variables.push_back("\u03b8" + std::to_string(sis.barras[i].id));
    for (int i : res.pq) res.variables.push_back("|V|" + std::to_string(sis.barras[i].id));

    const MatrizCompleja Y = construirYbus(sis, true);
    const MatrizCompleja Yserie = construirYbus(sis, false);

    std::vector<double> vm(n), va(n);
    for (int i = 0; i < n; ++i) {
        vm[i] = sis.barras[i].vm;
        va[i] = gradosARadianes(sis.barras[i].va);
    }

    const int na = static_cast<int>(res.pvpq.size());
    const int nq = static_cast<int>(res.pq.size());
    MatrizReal Bp(na, std::vector<double>(na, 0.0));
    MatrizReal Bpp(nq, std::vector<double>(nq, 0.0));
    for (int a = 0; a < na; ++a)
        for (int b = 0; b < na; ++b)
            Bp[a][b] = -Yserie[res.pvpq[a]][res.pvpq[b]].imag();
    for (int a = 0; a < nq; ++a)
        for (int b = 0; b < nq; ++b)
            Bpp[a][b] = -Y[res.pq[a]][res.pq[b]].imag();

    res.convergio = false;
    res.error = std::numeric_limits<double>::infinity();

    for (int it = 1; it <= maxIter; ++it) {
        const Potencias pot = calcularPotencias(Y, vm, va);

        IteracionDesacoplado paso;
        paso.numero = it;
        for (int i : res.pvpq) paso.dP.push_back((res.ps[i] - pot.P[i]) / vm[i]);
        for (int i : res.pq) paso.dQ.push_back((res.qs[i] - pot.Q[i]) / vm[i]);
        double error = 0.0;
        for (double v : paso.dP) error = std::max(error, std::abs(v));
        for (double v : paso.dQ) error = std::max(error, std::abs(v));
        paso.error = error;
        res.error = error;
        res.iteraciones = it;

        if (error < tol) {
            res.convergio = true;
            paso.vm = vm;
            paso.vaGrados = angulosEnGrados(va);
            res.trazaDes.push_back(paso);
            break;
        }
        if (it == maxIter) {
            paso.vm = vm;
            paso.vaGrados = angulosEnGrados(va);
            res.trazaDes.push_back(paso);
            break;
        }

        if (na > 0) {
            paso.dVa = resolverSistema(Bp, paso.dP);
            for (int a = 0; a < na; ++a) va[res.pvpq[a]] += paso.dVa[a];
        }
        if (nq > 0) {
            paso.dVm = resolverSistema(Bpp, paso.dQ);
            for (int a = 0; a < nq; ++a) vm[res.pq[a]] *= (1.0 + paso.dVm[a]);
        }
        paso.vm = vm;
        paso.vaGrados = angulosEnGrados(va);
        res.trazaDes.push_back(paso);
    }

    const Potencias potFinal = calcularPotencias(Y, vm, va);
    res.vm = vm;
    res.vaRad = va;
    res.P = potFinal.P;
    res.Q = potFinal.Q;
    return res;
}

ResultadoFlujo flujoDC(const Sistema& sis) {
    const int n = sis.n();
    if (n == 0) throw std::runtime_error("El sistema no tiene barras.");

    ResultadoFlujo res;
    res.metodo = "Flujo DC";
    clasificarBarras(sis, res);
    if (res.slack.empty()) throw std::runtime_error("El flujo DC necesita una barra slack.");

    MatrizReal B(n, std::vector<double>(n, 0.0));
    std::vector<double> inyShift(n, 0.0);
    for (const Linea& ln : sis.lineas) {
        if (!std::isfinite(ln.x) || ln.x == 0.0 || !std::isfinite(ln.tap) || ln.tap <= 0.0) {
            throw std::runtime_error("El flujo DC requiere X distinta de cero y tap positivo.");
        }
        const int i = sis.indice(ln.desde);
        const int j = sis.indice(ln.hacia);
        if (i < 0 || j < 0) {
            throw std::runtime_error("Linea con barra inexistente: " + std::to_string(ln.desde) +
                                     "-" + std::to_string(ln.hacia));
        }
        const double bij = 1.0 / (ln.x * ln.tap);
        B[i][i] += bij;
        B[j][j] += bij;
        B[i][j] -= bij;
        B[j][i] -= bij;
        const double pshift = -bij * gradosARadianes(ln.shift);
        inyShift[i] += pshift;
        inyShift[j] -= pshift;
    }

    std::vector<double> theta(n, 0.0);
    for (int i : res.slack) theta[i] = gradosARadianes(sis.barras[i].va);

    const int na = static_cast<int>(res.pvpq.size());
    if (na > 0) {
        MatrizReal A(na, std::vector<double>(na, 0.0));
        std::vector<double> rhs(na, 0.0);
        for (int a = 0; a < na; ++a) {
            const int i = res.pvpq[a];
            for (int b = 0; b < na; ++b) A[a][b] = B[i][res.pvpq[b]];
            double s = res.ps[i] - sis.barras[i].gs - inyShift[i];
            for (int k : res.slack) s -= B[i][k] * theta[k];
            rhs[a] = s;
        }
        const std::vector<double> sol = resolverSistema(A, rhs);
        for (int a = 0; a < na; ++a) theta[res.pvpq[a]] = sol[a];
    }

    std::vector<double> P(n, 0.0);
    for (int i = 0; i < n; ++i) {
        double s = inyShift[i] + sis.barras[i].gs;
        for (int j = 0; j < n; ++j) s += B[i][j] * theta[j];
        P[i] = s;
    }

    res.convergio = true;
    res.iteraciones = 1;
    res.error = 0.0;
    res.vm.assign(n, 1.0);
    res.vaRad = theta;
    res.P = P;
    res.Q.assign(n, 0.0);
    res.matrizB = B;
    res.thetaGrados = angulosEnGrados(theta);
    return res;
}

}  // namespace motor
