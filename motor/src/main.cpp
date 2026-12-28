// Motor de calculo: lee una peticion JSON por stdin y responde por stdout.
// Uso: motor_cli < peticion.json
#include <iostream>
#include <string>

#include "json.hpp"
#include "motor/falla.hpp"
#include "motor/flujo_potencia.hpp"
#include "motor/linalg.hpp"
#include "motor/modelo.hpp"
#include "motor/temas.hpp"
#include "motor/ybus.hpp"

using nlohmann::json;

namespace {

json matrizAJson(const motor::MatrizReal& M) {
    json out = json::array();
    for (const auto& fila : M) out.push_back(fila);
    return out;
}

json matrizComplejaAJson(const motor::MatrizCompleja& M) {
    json re = json::array(), im = json::array();
    for (const auto& fila : M) {
        json fr = json::array(), fi = json::array();
        for (const auto& z : fila) {
            fr.push_back(z.real());
            fi.push_back(z.imag());
        }
        re.push_back(fr);
        im.push_back(fi);
    }
    return {{"re", re}, {"im", im}};
}

json complejoAJson(const std::complex<double>& z) {
    return {{"re", z.real()},
            {"im", z.imag()},
            {"mag", std::abs(z)},
            {"ang_grados", motor::radianesAGrados(std::arg(z))}};
}

motor::Sistema leerSistema(const json& j) {
    motor::Sistema sis;
    sis.nombre = j.value("nombre", "");
    sis.baseMva = j.value("base_mva", 100.0);
    for (const auto& jb : j.at("barras")) {
        motor::Barra b;
        b.id = jb.at("id").get<int>();
        b.tipo = jb.value("tipo", std::string("pq"));
        b.vm = jb.value("vm", 1.0);
        b.va = jb.value("va", 0.0);
        b.pd = jb.value("pd", 0.0);
        b.qd = jb.value("qd", 0.0);
        b.pg = jb.value("pg", 0.0);
        b.qg = jb.value("qg", 0.0);
        b.qmin = jb.value("qmin", -999.0);
        b.qmax = jb.value("qmax", 999.0);
        b.gs = jb.value("gs", 0.0);
        b.bs = jb.value("bs", 0.0);
        sis.barras.push_back(b);
    }
    for (const auto& jl : j.at("lineas")) {
        motor::Linea ln;
        ln.desde = jl.at("desde").get<int>();
        ln.hacia = jl.at("hacia").get<int>();
        ln.r = jl.value("r", 0.0);
        ln.x = jl.value("x", 0.01);
        ln.b = jl.value("b", 0.0);
        ln.tap = jl.value("tap", 1.0);
        ln.shift = jl.value("shift", 0.0);
        sis.lineas.push_back(ln);
    }
    return sis;
}

json ejecutarFlujoPotencia(const json& req) {
    const motor::Sistema sis = leerSistema(req.at("sistema"));
    const json opt = req.value("opciones", json::object());
    const std::string algoritmo = opt.value("algoritmo", std::string("newton_raphson"));
    const double tol = opt.value("tol", 1e-10);
    const int maxIter = opt.value("max_iter", 50);

    motor::ResultadoFlujo r;
    if (algoritmo == "newton_raphson") {
        r = motor::newtonRaphson(sis, tol, maxIter);
    } else if (algoritmo == "gauss_seidel") {
        r = motor::gaussSeidel(sis, tol, maxIter);
    } else if (algoritmo == "desacoplado_rapido") {
        r = motor::desacopladoRapido(sis, tol, maxIter);
    } else if (algoritmo == "flujo_dc") {
        r = motor::flujoDC(sis);
    } else {
        throw std::runtime_error("Algoritmo no implementado todavia: " + algoritmo);
    }
    const motor::MatrizCompleja Y = motor::construirYbus(sis, true);

    json out;
    out["ok"] = true;
    json res;
    res["metodo"] = r.metodo;
    res["algoritmo"] = algoritmo;
    res["convergio"] = r.convergio;
    res["iteraciones"] = r.iteraciones;
    res["error"] = r.error;
    res["tolerancia"] = tol;
    res["max_iter"] = maxIter;
    res["ybus"] = matrizComplejaAJson(Y);

    json idx = json::object();
    idx["slack"] = r.slack;
    idx["pv"] = r.pv;
    idx["pq"] = r.pq;
    idx["pvpq"] = r.pvpq;
    res["indices"] = idx;
    res["variables"] = r.variables;
    res["ps"] = r.ps;

    json barras = json::array();
    for (int i = 0; i < sis.n(); ++i) {
        const motor::Barra& b = sis.barras[i];
        json jb;
        jb["id"] = b.id;
        jb["tipo"] = b.tipo;
        jb["tipo_etiqueta"] = b.tipoEtiqueta();
        jb["base_mva"] = sis.baseMva;
        jb["vm"] = r.vm[i];
        jb["va_grados"] = motor::radianesAGrados(r.vaRad[i]);
        jb["P_pu"] = r.P[i];
        jb["Q_pu"] = r.Q[i];
        jb["P_mw"] = r.P[i] * sis.baseMva;
        jb["Q_mvar"] = r.Q[i] * sis.baseMva;
        jb["pd_mw"] = b.pd * sis.baseMva;
        jb["qd_mvar"] = b.qd * sis.baseMva;
        jb["pg_mw"] = (b.tipoNum() == 2 ? r.P[i] + b.pd : b.pg) * sis.baseMva;
        jb["qg_mvar"] = (b.tipoNum() == 2 ? r.Q[i] + b.qd : (b.tipoNum() == 1 ? r.Q[i] + b.qd : b.qg)) * sis.baseMva;
        barras.push_back(jb);
    }
    res["barras"] = barras;

    json traza = json::array();
    for (const auto& p : r.traza) {
        json jp;
        jp["numero"] = p.numero;
        jp["error"] = p.error;
        jp["dP"] = p.dP;
        jp["dQ"] = p.dQ;
        jp["jacobiano"] = matrizAJson(p.jacobiano);
        jp["dx"] = p.dx;
        jp["vm"] = p.vm;
        jp["va_grados"] = p.vaGrados;
        jp["P"] = p.P;
        jp["Q"] = p.Q;
        traza.push_back(jp);
    }
    res["traza"] = traza;

    json trazaGS = json::array();
    for (const auto& p : r.trazaGS) {
        json jp;
        jp["numero"] = p.numero;
        jp["error"] = p.error;
        jp["vm"] = p.vm;
        jp["va_grados"] = p.vaGrados;
        trazaGS.push_back(jp);
    }
    res["traza_gs"] = trazaGS;

    json trazaDes = json::array();
    for (const auto& p : r.trazaDes) {
        json jp;
        jp["numero"] = p.numero;
        jp["error"] = p.error;
        jp["dP"] = p.dP;
        jp["dQ"] = p.dQ;
        jp["dVa"] = p.dVa;
        jp["dVm"] = p.dVm;
        jp["vm"] = p.vm;
        jp["va_grados"] = p.vaGrados;
        trazaDes.push_back(jp);
    }
    res["traza_desacoplado"] = trazaDes;

    if (algoritmo == "flujo_dc") {
        res["matriz_b"] = matrizAJson(r.matrizB);
        res["theta_grados"] = r.thetaGrados;
    }

    out["resultado"] = res;
    return out;
}

json ejecutarFalla(const json& req) {
    const motor::Sistema sis = leerSistema(req.at("sistema"));
    const json opt = req.value("opciones", json::object());
    const int barraId = opt.at("barra").get<int>();
    motor::OpcionesFalla op;
    op.tipo = opt.value("tipo", std::string("trifasica"));
    op.zf = opt.value("zf", 0.0);
    op.xGen = opt.value("x_gen", 0.2);
    op.x2Gen = opt.value("x2_gen", -1.0);
    op.x0Gen = opt.value("x0_gen", 0.05);
    op.z0Factor = opt.value("z0_factor", 3.0);
    op.baseKv = opt.value("base_kv", 0.0);

    const motor::ResultadoFlujo flujo = motor::newtonRaphson(sis, 1e-10, 50);
    if (!flujo.convergio) {
        throw std::runtime_error(
            "El flujo de potencia previo a la falla no convergio. Resuelve el flujo primero.");
    }
    std::vector<std::complex<double>> prefalla(sis.n());
    json prefallaJson = json::array();
    for (int i = 0; i < sis.n(); ++i) {
        prefalla[i] = std::polar(flujo.vm[i], flujo.vaRad[i]);
        prefallaJson.push_back({{"id", sis.barras[i].id},
                                {"vm", flujo.vm[i]},
                                {"va_grados", motor::radianesAGrados(flujo.vaRad[i])}});
    }

    const motor::ResultadoFalla r = motor::calcularFalla(sis, prefalla, barraId, op);
    json res;
    res["metodo"] = "falla";
    res["tipo"] = r.tipo;
    res["nombre_tipo"] = r.nombreTipo;
    res["barra"] = r.barraId;
    res["zf"] = r.zf;
    res["base_mva"] = sis.baseMva;
    res["v_prefalla"] = complejoAJson(r.vPrefalla);
    res["z1"] = complejoAJson(r.z1);
    res["z2"] = complejoAJson(r.z2);
    res["z0"] = complejoAJson(r.z0);
    res["i1"] = complejoAJson(r.i1);
    res["i2"] = complejoAJson(r.i2);
    res["i0"] = complejoAJson(r.i0);
    res["ia"] = complejoAJson(r.ia);
    res["ib"] = complejoAJson(r.ib);
    res["ic"] = complejoAJson(r.ic);
    res["corriente_max_pu"] = r.corrienteMaxPu();
    res["scc_mva"] = r.sccMva[r.barra];
    res["prefalla"] = prefallaJson;
    res["flujo"] = {{"convergio", flujo.convergio}, {"iteraciones", flujo.iteraciones}};
    res["ybus1"] = matrizComplejaAJson(r.yBus1);
    res["ybus2"] = matrizComplejaAJson(r.yBus2);
    res["ybus0"] = matrizComplejaAJson(r.yBus0);
    res["zbus1"] = matrizComplejaAJson(r.zBus1);
    res["zbus2"] = matrizComplejaAJson(r.zBus2);
    res["zbus0"] = matrizComplejaAJson(r.zBus0);
    if (op.baseKv > 0.0) {
        const double ib = sis.baseMva * 1000.0 / (std::sqrt(3.0) * op.baseKv);
        res["base_kv"] = op.baseKv;
        res["corriente_base_a"] = ib;
        res["ia_a"] = std::abs(r.ia) * ib;
        res["ib_a"] = std::abs(r.ib) * ib;
        res["ic_a"] = std::abs(r.ic) * ib;
        res["corriente_max_a"] = r.corrienteMaxPu() * ib;
    } else {
        res["base_kv"] = 0.0;
        res["corriente_base_a"] = nullptr;
        res["ia_a"] = nullptr;
        res["ib_a"] = nullptr;
        res["ic_a"] = nullptr;
        res["corriente_max_a"] = nullptr;
    }

    json barras = json::array();
    for (int i = 0; i < sis.n(); ++i) {
        barras.push_back({{"id", sis.barras[i].id},
                           {"scc_mva", r.sccMva[i]},
                           {"v_a", complejoAJson(r.va[i])},
                           {"v_b", complejoAJson(r.vb[i])},
                           {"v_c", complejoAJson(r.vc[i])},
                           {"v_1", complejoAJson(r.v1[i])},
                           {"v_2", complejoAJson(r.v2[i])},
                           {"v_0", complejoAJson(r.v0[i])}});
    }
    res["barras"] = barras;
    return {{"ok", true}, {"resultado", res}};
}

json ejecutarLineaTransmision(const json& req) {
    const json opt = req.value("opciones", json::object());
    motor::OpcionesLinea op;
    op.modelo = opt.value("modelo", std::string("pi_nominal"));
    op.frecuencia = opt.value("frecuencia", 60.0);
    op.longitudKm = opt.value("longitud_km", 200.0);
    op.rOhmKm = opt.value("r_ohm_km", 0.032);
    op.xOhmKm = opt.value("x_ohm_km", 0.35);
    op.bSiemensKm = opt.value("b_us_km", 4.2) * 1e-6;
    op.vrKv = opt.value("vr_kv", 327.75);
    op.pMw = opt.value("p_mw", 700.0);
    op.qMvar = opt.value("q_mvar", -99.7446);

    const motor::ResultadoLinea r = motor::calcularLineaTransmision(op);
    json res;
    res["modelo"] = r.modelo;
    res["larga"] = r.larga;
    res["frecuencia"] = r.frecuencia;
    res["longitud_km"] = r.longitudKm;
    res["r_ohm_km"] = r.rOhmKm;
    res["x_ohm_km"] = r.xOhmKm;
    res["b_us_km"] = r.bSiemensKm * 1e6;
    res["vr_kv"] = r.vrKv;
    res["p_mw"] = r.pMw;
    res["q_mvar"] = r.qMvar;
    res["z_km"] = complejoAJson(r.zKm);
    res["y_km"] = complejoAJson(r.yKm);
    res["z_total"] = complejoAJson(r.zTotal);
    res["y_total"] = complejoAJson(r.yTotal);
    res["A"] = complejoAJson(r.A);
    res["B"] = complejoAJson(r.B);
    res["C"] = complejoAJson(r.C);
    res["D"] = complejoAJson(r.D);
    res["vr_fase_kv"] = complejoAJson(r.vrFaseKv);
    res["sr_mva"] = complejoAJson(r.srMva);
    res["ir_ka"] = complejoAJson(r.irKva);
    res["vs_fase_kv"] = complejoAJson(r.vsFaseKv);
    res["is_ka"] = complejoAJson(r.isKva);
    res["ss_mva"] = complejoAJson(r.ssMva);
    res["vs_ll_kv"] = r.vsLlKv;
    res["vs_ang_grados"] = r.vsAngGrados;
    res["vr0_ll_kv"] = r.vr0LlKv;
    res["regulacion_pct"] = r.regulacionPct;
    res["eficiencia_pct"] = r.eficienciaPct;
    res["perdidas_mw"] = r.perdidasMw;
    res["sil_mw"] = r.silMw;
    res["zc_ohm"] = r.zcOhm;
    res["gamma_real"] = r.gammaReal;
    res["gamma_imag"] = r.gammaImag;
    res["theta"] = r.theta;
    return {{"ok", true}, {"resultado", res}};
}

json ejecutarZbus(const json& req) {
    const json opt = req.value("opciones", json::object());
    const std::string modo = opt.value("modo", std::string("construccion"));
    json res;
    if (modo == "construccion") {
        std::vector<motor::ModificacionZbus> mods;
        for (const auto& jm : opt.value("pasos", json::array())) {
            motor::ModificacionZbus m;
            m.tipo = jm.value("tipo", 1);
            m.r = jm.value("zb_r", 0.0);
            m.x = jm.value("zb_x", 0.0);
            m.i = jm.value("i", 0);
            m.j = jm.value("j", 0);
            mods.push_back(m);
        }
        if (mods.empty()) {
            throw std::runtime_error("Agrega al menos un paso para construir la matriz Zbus.");
        }
        const std::vector<motor::PasoZbus> pasos = motor::construirZbus(mods);
        res["modo"] = "construccion";
        res["n"] = static_cast<int>(pasos.back().zbus.size());
        json jpasos = json::array();
        for (const auto& p : pasos) {
            jpasos.push_back({{"numero", p.numero},
                              {"tipo", p.tipo},
                              {"i", p.i},
                              {"j", p.j},
                              {"zb", complejoAJson(p.zb)},
                              {"zbus", matrizComplejaAJson(p.zbus)}});
        }
        res["pasos"] = jpasos;
        res["zbus"] = matrizComplejaAJson(pasos.back().zbus);
    } else if (modo == "red") {
        if (!req.contains("sistema")) {
            throw std::runtime_error("Falta el sistema para calcular la Zbus de la red.");
        }
        const motor::Sistema sis = leerSistema(req.at("sistema"));
        if (sis.n() == 0) throw std::runtime_error("El sistema no tiene barras.");
        motor::MatrizCompleja Y = motor::construirYbus(sis, true);
        motor::MatrizCompleja Z;
        bool conGeneradores = false;
        try {
            Z = motor::invertirMatrizCompleja(
                Y, "admitancias de la red (Ybus). Revisa que no haya barras sin camino a tierra");
        } catch (const std::exception& errorYbus) {
            // Red sin admitancias a tierra (lineas sin capacitancia): se agrega la
            // reactancia de los generadores en las barras PV y slack.
            const double xGen = 0.2;
            bool tieneGenerador = false;
            for (int k = 0; k < sis.n(); ++k) {
                const motor::Barra& b = sis.barras[k];
                if (b.tipo != "pv" && b.tipo != "slack") continue;
                Y[k][k] += std::complex<double>(0.0, -1.0 / xGen);
                tieneGenerador = true;
            }
            if (!tieneGenerador) throw;
            Z = motor::invertirMatrizCompleja(
                Y, "admitancias de la red (Ybus) con generadores a tierra");
            conGeneradores = true;
        }
        res["modo"] = "red";
        res["n"] = sis.n();
        res["incluye_generadores"] = conGeneradores;
        json ids = json::array();
        for (const auto& b : sis.barras) ids.push_back(b.id);
        res["barras"] = ids;
        res["ybus"] = matrizComplejaAJson(Y);
        res["zbus"] = matrizComplejaAJson(Z);
    } else {
        throw std::runtime_error("Modo de Zbus desconocido: " + modo);
    }
    return {{"ok", true}, {"resultado", res}};
}

json ejecutarPorUnidad(const json& req) {
    const json opt = req.value("opciones", json::object());
    motor::OpcionesPorUnidad op;
    op.sBase = opt.value("s_base", 100.0);
    op.vBase1 = opt.value("v_base1", 220.0);
    op.vBase2 = opt.value("v_base2", 66.0);
    op.sNom = opt.value("s_nom", 60.0);
    op.vNom1 = opt.value("v_nom1", 220.0);
    op.vNom2 = opt.value("v_nom2", 66.0);
    op.zPct = opt.value("z_pct", 10.0);
    op.tapPct = opt.value("tap_pct", 5.0);
    op.v1Pu = opt.value("v1_pu", 1.0);
    op.pMw = opt.value("p_mw", 50.0);
    op.qMvar = opt.value("q_mvar", 20.0);

    const motor::ResultadoPorUnidad r = motor::calcularPorUnidad(op);
    json res;
    res["z_base1_ohm"] = r.zBase1;
    res["z_base2_ohm"] = r.zBase2;
    res["i_base1_a"] = r.iBase1;
    res["i_base2_a"] = r.iBase2;
    res["z_pu_propio"] = r.zPuPropio;
    res["z_pu_sistema"] = r.zPuSistema;
    res["ratio_nominal"] = r.ratioNominal;
    res["ratio_base"] = r.ratioBase;
    res["ratio_con_tap"] = r.ratioConTap;
    res["tap_pu"] = r.tapPu;
    res["p_pu"] = r.pPu;
    res["q_pu"] = r.qPu;
    res["convergio"] = r.convergio;
    res["iteraciones"] = r.iteraciones;
    auto barras = [&](const std::vector<double>& vm, const std::vector<double>& va) {
        json arr = json::array();
        for (size_t i = 0; i < vm.size(); ++i) {
            arr.push_back({{"id", static_cast<int>(i) + 1},
                           {"vm", vm[i]},
                           {"va_grados", motor::radianesAGrados(va[i])}});
        }
        return arr;
    };
    res["tensiones_con_tap"] = barras(r.vmConTap, r.vaConTap);
    res["tensiones_sin_tap"] = barras(r.vmSinTap, r.vaSinTap);
    res["v2_kv_con_tap"] = r.v2KvConTap;
    res["v2_kv_sin_tap"] = r.v2KvSinTap;
    res["s12_mva"] = complejoAJson(r.s12Mva);
    return {{"ok", true}, {"resultado", res}};
}

}  // namespace

int main() {
    try {
        json req;
        std::cin >> req;
        const std::string metodo = req.value("metodo", std::string("flujo_potencia"));
        json resp;
        if (metodo == "flujo_potencia") {
            resp = ejecutarFlujoPotencia(req);
        } else if (metodo == "falla") {
            resp = ejecutarFalla(req);
        } else if (metodo == "linea_transmision") {
            resp = ejecutarLineaTransmision(req);
        } else if (metodo == "zbus") {
            resp = ejecutarZbus(req);
        } else if (metodo == "por_unidad") {
            resp = ejecutarPorUnidad(req);
        } else {
            resp = {{"ok", false}, {"error", "Metodo no implementado todavia: " + metodo}};
        }
        std::cout << resp.dump() << std::endl;
        return 0;
    } catch (const std::exception& e) {
        json resp = {{"ok", false}, {"error", std::string(e.what())}};
        std::cout << resp.dump() << std::endl;
        return 0;
    }
}
