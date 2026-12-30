# Two-plate timer, nominal ESD.9 probe

On 2026-12-30, `esd9_tt_25C_typ` measured **0.1153183 nA** of standby supply
current at 100 µs. The proposed ESD.9 limit is 100 nA. This local probe covers
one point on the revised schematic. The earlier [fleet record](../20261226T101949Z/record.md)
identifies the single-plate DUT by SHA-256 `2d74972a9da25b0622a9f348f18c57fbb4b7977e7db3535cf0bdccc32c21d594`.

| Run input | Value |
|---|---|
| Corner | `mos_tt`, 25 °C, `res_typ`, `cap_typ`, VDDIO = 3.30 V |
| Simulator | ngspice 47, local `klt sim` build `14ac9485f78e7515be806b39154ee676270d2691` |
| PDK | IHP SG13G2 v0.3.0, `5cccb161f7492697cfa52eb14dc03beb00bdca9e` |
| Generated deck SHA-256 (also reported by klt) | `07dd56da86f7bf2e6bc32b462ecb782f73555511246a9f1cd8405558712db4d8` |
| Included `io_clamp_vddio.spice` SHA-256 (design, staged run and TB.2 copy) | `1c7c5d5edc5e12305ad64f3dfc4b246ef9cc2097efa0c8bcd58ed3cac1f12170` |

The generated deck includes `io_clamp_vddio.spice` and instantiates it as

```spice
Xdut VDDIO VSSR VDD VSS io_clamp_vddio wc=4000u nfc=80 wdp=400u ndp=8 wdn=5u rt_l=48u rt_b=7 cff=58u
```

The instance inherits `ct=82u`. Inside the DUT, `XCTimer_0` and `XCTimer_1`
each connect `NTRI VSSIO` to a `cap_cmim` with `w={ct}`, `l={ct/2}`,
giving 82 × 41 µm per device. The initial transient solution lists both
timer instances. At 100 µs, `NTRI` and `VDDIO` were 3.30000 V and `GCL`
was 2.998797 × 10⁻⁸ V. klt reported one passed unit, exit 0. [Simulator stdout](stdout.txt.gz).

For the GPIO TB.2 generation check, `tb2_pos_tt_25C_typ_typ.spice` (SHA-256
`f3330b6b18d6b69ad4b3dbbc6bf9a7e266c3d3e3b0651b38676a000a19f45810`) includes
the same DUT and calls `Xclamp vddio vssio vdd vss io_clamp_vddio`. This
instance also inherits the two default plates.

## Reproduce

From the repository root with the pinned klt on `PATH` and `PDK_ROOT` set to
the parent of `ihp-sg13g2` with the four OSDI models installed, run

```sh
export CLAMP_SCRATCH="$(mktemp -d)"
python3 sim/clamp-vddio/clamp_bench.py gen "$CLAMP_SCRATCH/gen" --only esd9
sim/clamp-vddio/run.sh probe esd9_tt_25C_typ
python3 sim/gpio-esd/esd_bench.py gen "$CLAMP_SCRATCH/tb2" io_gpio
sha256sum design/io_clamp_vddio.spice "$CLAMP_SCRATCH/gen/io_clamp_vddio.spice" \
  "$CLAMP_SCRATCH/out/probe/esd9_tt_25C_typ/esd9_tt_25C_typ/io_clamp_vddio.spice" \
  "$CLAMP_SCRATCH/tb2/io_clamp_vddio.spice"
```
