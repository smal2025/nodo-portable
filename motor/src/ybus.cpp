#include "motor/ybus.hpp"

#include <stdexcept>

namespace motor {

MatrizCompleja construirYbus(const Sistema& sis, bool incluirShunts) {
    const int n = sis.n();
    MatrizCompleja Y(n, std::vector<std::complex<double>>(n, {0.0, 0.0}));

    for (const Linea& ln : sis.lineas) {
        const int i = sis.indice(ln.desde);
        const int j = sis.indice(ln.hacia);
        if (i < 0 || j < 0) {
            throw std::runtime_error("Linea con barra inexistente: " +
                                     std::to_string(ln.desde) + "-" + std::to_string(ln.hacia));
        }
        const std::complex<double> y = ln.y();
        const std::complex<double> t = ln.tapComplejo();
        const double t2 = std::norm(t);  // |t|^2
        if (t2 < 1e-12) throw std::runtime_error("Tap nulo en una linea.");

        if (incluirShunts) {
            const std::complex<double> ysh(0.0, ln.b / 2.0);
            Y[i][i] += y / t2 + ysh / t2;
            Y[j][j] += y + ysh;
        } else {
            Y[i][i] += y / t2;
            Y[j][j] += y;
        }
        Y[i][j] -= y / std::conj(t);
        Y[j][i] -= y / t;
    }

    if (incluirShunts) {
        for (int k = 0; k < n; ++k) {
            const Barra& b = sis.barras[k];
            if (b.gs != 0.0 || b.bs != 0.0) Y[k][k] += std::complex<double>(b.gs, b.bs);
        }
    }
    return Y;
}

}  // namespace motor
