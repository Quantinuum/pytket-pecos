from collections import defaultdict

from pecos import WasmForeignObject
from pecos.engines.hybrid_engine import HybridEngine  # type: ignore
from pecos.protocols import ErrorModelProtocol  # type: ignore
from pytket.circuit import Circuit
from pytket.phir.api import pytket_to_phir
from pytket.utils.outcomearray import OutcomeArray
from pytket.wasm.wasm import WasmModuleHandler


def is_reglike(units):
    regmap = defaultdict(set)
    for unit in units:
        if len(unit.index) != 1:
            return False
        regmap[unit.reg_name].add(unit.index[0])
    return all(indices == set(range(len(indices))) for indices in regmap.values())


class Emulator:
    def __init__(
        self,
        circuit: Circuit,
        wasm: WasmModuleHandler | None = None,
        error_model: ErrorModelProtocol | None = None,
        qsim: str = "stabilizer",
        seed: int | None = None,
    ):
        if (not is_reglike(circuit.qubits)) or (not is_reglike(circuit.bits)):
            raise ValueError("Circuit contains units that do not belong to a register.")

        self._register_widths: dict[str, int] = defaultdict(int)
        for bit in circuit.bits:
            self._register_widths[bit.reg_name] += 1
        self.phir = pytket_to_phir(circuit)
        self.foreign_object = (
            None
            if wasm is None
            else WasmForeignObject.from_dict(
                {"fobj_class": WasmForeignObject, "wasm_bytes": wasm.bytecode()}
            )
        )
        self.engine = HybridEngine(qsim=qsim, error_model=error_model)
        self.engine.use_seed(seed)

    def run(self, n_shots, multithreading=False) -> OutcomeArray:
        runner = self.engine.run_multisim if multithreading else self.engine.run
        results = runner(self.phir, foreign_object=self.foreign_object, shots=n_shots)
        c_regs = sorted(results.keys())
        readouts = []
        for i in range(n_shots):
            readout = []
            for c_reg in c_regs:
                value = int(results[c_reg][i], 2)
                # PECOS may include a sign bit beyond the circuit's declared bits.
                readout.extend(
                    (value >> bit) & 1 for bit in range(self._register_widths[c_reg])
                )
            readouts.append(readout)
        return OutcomeArray.from_readouts(readouts)
