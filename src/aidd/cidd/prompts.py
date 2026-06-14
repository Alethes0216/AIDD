"""Static prompts used by the CIDD reproduction."""

PRIOR_KNOWLEDGE = """\
[Drug-likeness Priors]
1. Aim for compounds satisfying Lipinski's Rule of Five and Veber's rules.
2. Prefer common, synthesisable fragments; avoid rare ring systems unless strongly justified.
3. Avoid PAINS / toxic structural alerts: aniline, hydrazine/azo, Michael acceptors, epoxides, acyl halides, and free thiols on aromatic rings.
4. Maintain or improve interactions that the original ligand already makes with the pocket.
5. Replace strained or unstable motifs with stable counterparts of similar geometry.
"""

SCAFFOLD_HOPPING_GUIDELINES = """\
[Scaffold Hopping Guidelines]
- Replace the central core while preserving pharmacophore geometry.
- Allowed moves include ring contraction/expansion, ring opening and closure, and common bioisosteric ring replacement.
- Avoid changes that flip pharmacophore vectors or introduce known toxic systems.
"""

SIDE_CHAIN_METHODS = """\
[Side-chain Modification Methods]
- Bioisosteric replacement: -COOH <-> tetrazole; -CONH2 <-> sulfonamide; halogens within size constraints.
- Positional walk: shift a substituent on an aromatic ring by one position.
- Functional-group homologation: -CH3 <-> -CH2CH3, -OMe <-> -OEt, when there is room.
- Polar/non-polar swap when local pocket polarity suggests it.
"""

