// Utilidades lineales basicas (sistemas densos pequenos).
#pragma once

#include <algorithm>
#include <cmath>
#include <complex>
#include <stdexcept>
#include <string>
#include <vector>

namespace motor {

using MatrizReal = std::vector<std::vector<double>>;
using MatrizCompleja = std::vector<std::vector<std::complex<double>>>;

// Resuelve A * x = b por eliminacion de Gauss con pivoteo parcial.
inline std::vector<double> resolverSistema(MatrizReal A, std::vector<double> b) {
    const size_t n = b.size();
    for (size_t col = 0; col < n; ++col) {
        size_t pivote = col;
        double mejor = std::abs(A[col][col]);
        for (size_t fila = col + 1; fila < n; ++fila) {
            if (std::abs(A[fila][col]) > mejor) {
                mejor = std::abs(A[fila][col]);
                pivote = fila;
            }
        }
        if (mejor < 1e-14) {
            throw std::runtime_error("Jacobiano singular: revise islas y la barra slack.");
        }
        if (pivote != col) {
            std::swap(A[pivote], A[col]);
            std::swap(b[pivote], b[col]);
        }
        for (size_t fila = col + 1; fila < n; ++fila) {
            double factor = A[fila][col] / A[col][col];
            if (factor == 0.0) continue;
            for (size_t k = col; k < n; ++k) A[fila][k] -= factor * A[col][k];
            b[fila] -= factor * b[col];
        }
    }
    std::vector<double> x(n, 0.0);
    for (size_t i = n; i-- > 0;) {
        double s = b[i];
        for (size_t k = i + 1; k < n; ++k) s -= A[i][k] * x[k];
        x[i] = s / A[i][i];
    }
    return x;
}

// Invierte una matriz compleja cuadrada por Gauss-Jordan con pivoteo parcial.
// Lanza una excepcion si la matriz es singular.
inline MatrizCompleja invertirMatrizCompleja(MatrizCompleja A, const std::string& contexto) {
    const int n = static_cast<int>(A.size());
    MatrizCompleja B(n, std::vector<std::complex<double>>(n, {0.0, 0.0}));
    for (int i = 0; i < n; ++i) B[i][i] = 1.0;
    for (int col = 0; col < n; ++col) {
        int pivote = col;
        double mejor = std::abs(A[col][col]);
        for (int fila = col + 1; fila < n; ++fila) {
            if (std::abs(A[fila][col]) > mejor) {
                mejor = std::abs(A[fila][col]);
                pivote = fila;
            }
        }
        if (mejor < 1e-12) {
            throw std::runtime_error("No se pudo invertir la matriz de " + contexto + ".");
        }
        if (pivote != col) {
            std::swap(A[pivote], A[col]);
            std::swap(B[pivote], B[col]);
        }
        const std::complex<double> p = A[col][col];
        for (int k = 0; k < n; ++k) {
            A[col][k] /= p;
            B[col][k] /= p;
        }
        for (int fila = 0; fila < n; ++fila) {
            if (fila == col) continue;
            const std::complex<double> f = A[fila][col];
            if (f == std::complex<double>(0.0, 0.0)) continue;
            for (int k = 0; k < n; ++k) {
                A[fila][k] -= f * A[col][k];
                B[fila][k] -= f * B[col][k];
            }
        }
    }
    return B;
}

}  // namespace motor
