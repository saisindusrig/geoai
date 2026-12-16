# StruvoCivil Master Engineering Mathematics & Verification Specification

**Target Repo Path:** `docs/STRUVOCIVIL_MATH_SPECIFICATION.md`  
**Paired Code Modules:** `backend/app/core/engineering_constants.py`, `backend/tests/test_master_math_benchmarks.py`  
**Units & Precision:** Strict SI (`m`, `mm`, `N`, `kN`, `MPa`, `kPa`, `kg`, `s`, `rad`) in IEEE-754 `float64` with `allow_inf_nan=False`. Rounding occurs only at presentation/BBS export.

---

## 1. Global Constants & Active Code Profiles (December 2026 Baseline)

* $g = 9.80665\text{ m/s}^2$, $\gamma_w = 9.81\text{ kN/m}^3$, $\gamma_{sw} = 10.05\text{ kN/m}^3$, $\rho_{\text{air}} = 1.225\text{ kg/m}^3$
* Thermal expansion: Steel $\alpha_s = 1.2 \times 10^{-5}/^\circ\text{C}$, Concrete $\alpha_c = 1.0 \times 10^{-5}/^\circ\text{C}$, Aluminum $\alpha_{al} = 2.3 \times 10^{-5}/^\circ\text{C}$
* **India:** IS 456:2000 (reaffirmed 2025), IS 13920:2016 (Amend 1 & 2), IS 1893 (Part 1):2016 (in force after withdrawal of Nov 2025 edition on 3 March 2026), IS 1893 (Part 4):2024, IS 1893 (Part 6):2022, IS 16700:2023, IS 1786:2008, IS 16172:2023, IS 800:2007, IS 875, IRC 6 / 22 / 37 / 58 / 78 / 112, IS 3370, IS 6403.
* **US / UK / EU:** ACI 318-25, AISC 360-22, ASCE 7-22, AASHTO LRFD (10th Ed.), BS EN 1992-1-1:2023, EN 1993, EN 1995, EN 1998, BS 8666:2020, ISO 3766:2003, FAA AC 150/5320-6G, UFC 3-340-02.

---

## 2. Closed-Form Section, Micro-Hardware & 3D CAD Geometry Math (1:1 Backend ↔ Frontend Parity)

### 2.1 ISO 261 / ISO 898-1 Fasteners (Collection 1)
* Pitch diameter: $d_2 = d - 0.649519\,P$
* Core/minor diameter: $d_3 = d - 1.226869\,P$
* Tensile stress area: $A_s = \frac{\pi}{4}\left(\frac{d_2 + d_3}{2}\right)^2 = \frac{\pi}{4}(d - 0.938194\,P)^2$
* Hex across-corners: $e = \frac{2}{\sqrt{3}}s$; bearing area $A_b = \frac{\pi}{4}(d_w^2 - d_h^2)$
* HSFG shear/tension interaction: $(V_{sb}/V_{db})^2 + (T_b/T_{db})^2 \le 1.0$, preload $F_o = 0.7 f_{ub} A_s$
* DIN 127 spring lock washer helical length: $L_{\text{helix}} = \sqrt{(\pi D_m)^2 + h_{\text{pitch}}^2}$

### 2.2 Filleted Rolled & Fabricated Structural Sections (Collection 4)
* Filleted I/H section: $A_{\text{fil}} = (4 - \pi)r_1^2$, $A = 2 b_f t_f + h_w t_w + A_{\text{fil}}$, $I_y = \frac{b_f h^3 - (b_f - t_w)h_w^3}{12} + A_{\text{fil}}(h_w/2 - 0.2234 r_1)^2$
* Castellated/cellular net properties: $A_{\text{net}} = A - h_o t_w$, $I_{y,\text{net}} = I_y - t_w h_o^3 / 12$
* EN 10210 rounded-corner RHS/SHS: $A = 2t(H+B-2t) - (4-\pi)(r_o^2 - r_i^2)$, $J = 4 A_m^2 t / p_m$
* CHS: $A = \frac{\pi}{4}(D^2 - d_i^2)$, $I_y = I_z = \frac{\pi}{64}(D^4 - d_i^4)$, $J = 2 I_y$
* Angle principal axes: $\tan(2\alpha) = 2 I_{yz}/(I_z - I_y)$
* Hyperbolic cooling tower (12-segment Gauss-Simpson): $r(z) = r_t\sqrt{1 + ((z - z_t)/b_{\text{hyp}})^2}$
* Watertight thickened `shell_grid`: offset top/bottom surfaces $\pm(t_s/2)\hat{n}_{i,j}$ + closed 4-edge perimeter skirts (`is_watertight == True` across GLB, OpenCASCADE STEP, Three.js, CesiumJS).

---

## 3. 12-DOF 3D Direct Stiffness FEA Solver & Auto-Sizing (Categories 1–5)

* Local 12×12 Euler-Bernoulli stiffness $[k_e]$ with axial $EA/L$, torsion $GJ/L$, and biaxial bending $12EI/L^3, 6EI/L^2, 4EI/L, 2EI/L$.
* Exact static condensation for pinned/moment-released ends: $[k_{e,\text{cond}}] = [k_{rr}] - [k_{rc}][k_{cc}]^{-1}[k_{cr}]$.
* Tension-only cables: axial stiffness only; post-solve $N \le 0$ flags `CABLE_COMPRESSION_SLACK`.
* Global UDL vector decomposition on inclined members: $\vec{w}_{\text{loc}} = [R]\vec{w}_{\text{glob}}$, with intra-span Hermite + UDL deflection.
* Wind pressure: $p_z = 0.6 V_z^2 \times 10^{-3}\text{ kPa}$ (IS 875); Seismic base shear: $A_h = (Z/2) I (S_a/g) / R$, $Q_i = V_B W_i h_i^2 / \sum W_j h_j^2$ (IS 1893:2016).
* 9 governing ULS/SLS load combinations; mandatory global residual $< 10^{-4}\text{ kN}$, $FS_{ot} \ge 1.50$, $FS_{sl} \ge 1.50$, P-Delta $\theta \le 0.10$, drift $\le H/250$–$H/400$, and 4-iteration autonomous auto-sizer (stiffening, catalog section step-up, footing enlargement or tension-pile switching on ULS-4 uplift).

---

## 4. Reinforced Concrete Strength & 8-Layer Rebar / BBS / Seismic Math (Collection 2)

* IS 456 flexure $A_{st}$, shear $\tau_c$, Bresler biaxial column interaction $(M_{ux}/M_{ux1})^{\alpha_n} + (M_{uy}/M_{uy1})^{\alpha_n} \le 1.0$, and two-way punching shear at $d/2$.
* Unit mass: $w = \phi^2 / 162.2\text{ kg/m}$.
* Appendix A exact cover offsets: tie CL $= c_{\text{nom}} + d_{\text{tie}}/2$, main bar CL $= c_{\text{nom}} + d_{\text{tie}} + d_{\text{bar}}/2$, earth-cast footings $c_{\text{nom}} \ge 75\text{ mm}$.
* True circular-arc mandrel cut length: $R_c = D_m/2 + \phi/2$, tangent trim $T = R_c \tan(\theta/2)$, arc $L_{\text{arc}} = R_c \theta$.
* Development length (IS 456 Cl. 26.2): $L_d = \phi(0.87 f_y)/(4 \tau_{bd,\text{eff}})$; IS 13920:2016 seismic confinement ($l_o, s_o, 2d$, 135° hooks $\ge \max(10d_{st}, 75\text{ mm})$, $A_{sh}$, joint-core hoops) + vibrator needle void checks ($\ge 60\times 60\text{ mm}$ for $\varnothing 50\text{ mm}$ needle).

---

## 5. Geotechnical, Foundations & Retaining Math (Category 15 + Collection 3)

* Bilinear DEM interpolation + prismoidal cut-and-fill $V = (\Delta s / 6)(A_1 + 4 A_m + A_2)$.
* Meyerhof / IS 6403 bearing capacity with groundwater reduction ($R_w, R'_w$), eccentric contact pressure $q_{\max,\min} = (P_v/BL)(1 \pm 6|e_x|/B \pm 6|e_y|/L) \le \text{SBC}$, and 2:1 layered settlement.
* Deep piles: static $\alpha$-method (cohesive) + Meyerhof $N_q^*$ (cohesionless) axial compression & tension capacity.
* Retaining walls: Rankine $K_a, K_p$ + Mononobe-Okabe seismic $K_{ae}$, sliding $FS \ge 1.50$, overturning $FS \ge 2.00$ ($1.50$ seismic).

---

## 6. Transport, Bridge, Road, Rail, Tunnel & Aviation Math (Categories 6–10)

* **Bridges:** Moving-load envelopes (IRC 6/112, AASHTO HL-93), Nelson shear studs $Q_n$, Lacey river scour $d_{sm} = 1.34(D_b^2/K_{sf})^{1/3}$, pier hydrodynamic drag $F = 0.52 K_{\text{pier}} V^2 b_p h_w$, thermal expansion $\Delta L = \alpha L \Delta T$, constant-grade parabolic approach ramps ($g \le 6\%$).
* **Roads:** Superelevation $e + f = V^2 / (127R)$, spiral transition $L_s$, stopping sight distance $SSD$, vertical parabolic PVI curves, ESAL & AASHTO/IRC 37/58 pavement thickness.
* **Railways:** Equilibrium cant $C_{\text{eq}} = G_d V^2 / (127R)$, cant deficiency $C_d$, CWR thermal force $P = E_s A_{\text{rail}} \alpha_s \Delta T$.
* **Tunnels:** Geostatic overburden, Muir Wood/Curtis circular lining hoop thrust $N_{\text{hoop}}$ & bending $M_{\max}$, buoyancy $FS_{\text{buoy}} \ge 1.20$.
* **Aviation:** Westergaard radius of relative stiffness $\ell = [E_c h^3 / (12(1-\nu^2)k)]^{1/4}$ and edge stress $\sigma_{\text{edge}}$.

---

## 7. Dams, Hydraulic, Water, Marine, Silo, Energy, MEPF & Defense Math (Categories 5, 11–14, 16–17)

* **Dams & Hydraulic:** USACE EM 1110-2-2200 gravity dam stability + Westergaard seismic hydrodynamic thrust $0.555 k_h \gamma_w H_w^2$, USBR Ogee crest & discharge $Q = C_d L H^{3/2}$, hydraulic jump sequent depth $y_2$, Manning open-channel flow.
* **Water, Tanks & Silos:** IS 3370 / AWWA tank hoop tension, API 650 shell thickness, Janssen granular silo wall pressure, pipeline bend thrust block $F = 2 P A \sin(\theta/2)$.
* **Marine & Offshore:** Hudson breakwater armor weight $W = \gamma_r H_s^3 / [K_D (S_r - 1)^3 \cot\alpha]$, Morison wave force, PIANC berthing energy.
* **Energy & Cranes:** IEC 61400-1 wind turbine rotor thrust & overturning, TIA-222 / IS 802 lattice tower drag, EOT crane $+25\%$ vertical impact / $10\%$ lateral surge.
* **MEPF:** Darcy-Weisbach + Colebrook + Huebscher HVAC duct equal friction, Hazen-Williams pipe loss & Joukowsky surge, 3-phase/1-phase voltage drop ($\le 3\%/5\%$), NFPA-13 sprinkler duty.
* **Site Physics & Defense:** Solar declination/altitude/azimuth, least-squares terrain runoff plane, IS 1893 Part 6:2022 seismic base isolation ($T_{\text{eff}}, D_D, V_b$), Hopkinson-Cranz blast scaled distance $Z = R / W_{\text{TNT}}^{1/3}$.

---

## 8. Mandatory 10 Closed-Form Analytical Benchmarks (`pytest`)

All 10 benchmarks in `backend/tests/test_master_math_benchmarks.py` must pass locally before every commit:
1. Cantilever deflection & root moment (`< 0.05%`)
2. 3-Hinged parabolic arch thrust (`< 0.01%`)
3. Global overturning/sliding stability & equilibrium (`< 1e-4 kN`)
4. ISO 261/898-1 M20 bolt stress area & core diameter (`< 0.05%`)
5. IS 456 M30/Fe500D development length & IS 1786 unit mass (`< 0.1%`)
6. Meyerhof bearing factors & rigid eccentric pad pressures (`< 0.1%`)
7. USACE gravity dam stability & USBR Ogee discharge (`< 0.1%`)
8. Hudson Tetrapod breakwater armor weight (`< 0.5%`)
9. Highway superelevation & broad-gauge rail equilibrium cant (`< 0.1%`)
10. Strict catalog identity Pre-Save BIM QA gate (`0` `identity: null` parts)
