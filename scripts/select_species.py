#!/usr/bin/env python3
"""Select N phylogenetically diverse species from multiz100way.

Each species has an approximate divergence time from human (in Mya).
For N species, we want to maximize phylogenetic spread across the tree.

Strategy: order species by divergence time, then pick N species using
even quantile spacing on log-time (since the tree is log-distributed).
"""

# Approximate divergence times from human in Mya
# Sources: TimeTree of Life, UCSC multiz100way phylogeny
# Format: assembly → (common_name, divergence_Mya)
SPECIES_DIVERGENCE = {
    # Great apes (~6-15 Mya)
    "panTro4":    ("chimp", 6),
    "gorGor3":    ("gorilla", 9),
    "ponAbe2":    ("orangutan", 15),
    "nomLeu3":    ("gibbon", 20),

    # Old world monkeys (~25-30 Mya)
    "rheMac3":    ("macaque", 29),
    "macFas5":    ("crab-eating_macaque", 29),
    "papAnu2":    ("baboon", 29),
    "chlSab2":    ("vervet_monkey", 29),

    # New world monkeys (~40 Mya)
    "calJac3":    ("marmoset", 43),
    "saiBol1":    ("squirrel_monkey", 43),

    # Tarsiers/lemurs (~65 Mya)
    "otoGar3":    ("bushbaby", 65),

    # Tree shrew (~85 Mya)
    "tupChi1":    ("tree_shrew", 85),

    # Rodents (~90 Mya from human)
    "mm10":       ("mouse", 90),
    "rn6":        ("rat", 90),
    "criGri1":    ("chinese_hamster", 90),
    "mesAur1":    ("golden_hamster", 90),
    "micOch1":    ("prairie_vole", 90),
    "cavPor3":    ("guinea_pig", 90),
    "speTri2":    ("squirrel", 90),
    "octDeg1":    ("degu", 90),
    "chiLan1":    ("chinchilla", 90),
    "jacJac1":    ("jerboa", 90),
    "hetGla2":    ("naked_mole_rat", 90),

    # Lagomorphs (~90 Mya)
    "oryCun2":    ("rabbit", 90),
    "ochPri3":    ("pika", 90),

    # Carnivores (~95 Mya)
    "canFam3":    ("dog", 95),
    "felCat8":    ("cat", 95),
    "musFur1":    ("ferret", 95),
    "ailMel1":    ("panda", 95),
    "odoRosDiv1": ("walrus", 95),
    "lepWed1":    ("weddell_seal", 95),

    # Bats (~95 Mya)
    "pteAle1":    ("black_flying_fox", 95),
    "pteVam1":    ("megabat", 95),
    "myoLuc2":    ("little_brown_bat", 95),
    "myoDav1":    ("davids_myotis", 95),
    "eptFus1":    ("big_brown_bat", 95),

    # Ungulates - Perissodactyls (~95 Mya)
    "equCab2":    ("horse", 95),
    "cerSim1":    ("white_rhino", 95),

    # Ungulates - Artiodactyls (~95 Mya)
    "bosTau8":    ("cow", 95),
    "oviAri3":    ("sheep", 95),
    "capHir1":    ("goat", 95),
    "panHod1":    ("tibetan_antelope", 95),
    "susScr3":    ("pig", 95),
    "vicPac2":    ("alpaca", 95),
    "camFer1":    ("camel", 95),

    # Cetaceans (~95 Mya)
    "turTru2":    ("dolphin", 95),
    "orcOrc1":    ("orca", 95),

    # Insectivores (~95 Mya)
    "sorAra2":    ("shrew", 95),
    "eriEur2":    ("hedgehog", 95),
    "conCri1":    ("star_nosed_mole", 95),

    # Other Laurasiatheria (~95 Mya)
    # (none additional)

    # Afrotheria (~100 Mya)
    "loxAfr3":    ("elephant", 100),
    "triMan1":    ("manatee", 100),
    "echTel2":    ("tenrec", 100),
    "chrAsi1":    ("cape_golden_mole", 100),
    "eleEdw1":    ("cape_elephant_shrew", 100),
    "oryAfe1":    ("aardvark", 100),

    # Xenarthra (~100 Mya)
    "dasNov3":    ("armadillo", 100),

    # Marsupials (~160 Mya)
    "monDom5":    ("opossum", 160),
    "sarHar1":    ("tasmanian_devil", 160),
    "macEug2":    ("wallaby", 160),

    # Monotremes (~190 Mya)
    "ornAna1":    ("platypus", 190),

    # Birds (~320 Mya)
    "galGal4":    ("chicken", 320),
    "melGal1":    ("turkey", 320),
    "anaPla1":    ("duck", 320),
    "taeGut2":    ("zebra_finch", 320),
    "geoFor1":    ("medium_ground_finch", 320),
    "zonAlb1":    ("white_throated_sparrow", 320),
    "ficAlb2":    ("collared_flycatcher", 320),
    "colLiv1":    ("rock_pigeon", 320),
    "amaVit1":    ("parrot", 320),
    "araMac1":    ("scarlet_macaw", 320),
    "melUnd1":    ("budgerigar", 320),
    "falPer1":    ("peregrine_falcon", 320),
    "falChe1":    ("saker_falcon", 320),
    "pseHum1":    ("tibetan_ground_jay", 320),

    # Crocodilians (~320 Mya)
    "allMis1":    ("american_alligator", 320),

    # Turtles (~320 Mya)
    "chrPic2":    ("painted_turtle", 320),
    "cheMyd1":    ("green_sea_turtle", 320),
    "pelSin1":    ("chinese_softshell_turtle", 320),
    "apaSpi1":    ("spiny_softshell_turtle", 320),

    # Lizards (~320 Mya)
    "anoCar2":    ("green_anole", 320),

    # Amphibians (~350 Mya)
    "xenTro7":    ("frog", 350),

    # Coelacanth (~415 Mya)
    "latCha1":    ("coelacanth", 415),

    # Bony fish - basal (~430 Mya)
    "lepOcu1":    ("spotted_gar", 430),

    # Teleosts (~430-450 Mya)
    "danRer10":   ("zebrafish", 430),
    "astMex1":    ("mexican_tetra", 430),
    "gadMor1":    ("atlantic_cod", 430),
    "oryLat2":    ("medaka", 430),
    "gasAcu1":    ("stickleback", 430),
    "tetNig2":    ("tetraodon", 430),
    "fr3":        ("fugu", 430),
    "takFla1":    ("yellowbelly_pufferfish", 430),
    "xipMac1":    ("southern_platyfish", 430),
    "oreNil2":    ("nile_tilapia", 430),
    "mayZeb1":    ("zebra_mbuna", 430),
    "punNye1":    ("pundamilia_nyererei", 430),
    "hapBur1":    ("burton_mouthbrooder", 430),
    "neoBri1":    ("princess_of_burundi", 430),

    # Lamprey (~500 Mya - jawless fish)
    "petMar2":    ("lamprey", 500),
}

# Reverse map: assembly → common name (for config files)
ASSEMBLY_TO_NAME = {asm: name for asm, (name, _) in SPECIES_DIVERGENCE.items()}


# ─── Phylotags (Greengenes-style, matching Evo2's pretraining format) ─────────
# Format: |D__<KINGDOM>;P__<PHYLUM>;C__<CLASS>;O__<ORDER>;F__<FAMILY>;G__<GENUS>;S__<GENUS>_<SPECIES>|
# Per Evo2 preprint section 4.2.2 (the example given is for E. coli).
# We use Animalia/Chordata as kingdom/phylum for all our vertebrate species.
# Note: a few groups (e.g., reptiles) are not strictly monophyletic in modern taxonomy
# but this matches the practical conventions used by NCBI and most reference databases.

TAXONOMY = {
    # Human (target)
    "hg38":       ("Animalia", "Chordata", "Mammalia", "Primates", "Hominidae", "Homo", "Homo sapiens"),

    # Tree shrew
    "tupChi1":    ("Animalia", "Chordata", "Mammalia", "Scandentia", "Tupaiidae", "Tupaia", "Tupaia chinensis"),

    # Rodents
    "mm10":       ("Animalia", "Chordata", "Mammalia", "Rodentia", "Muridae", "Mus", "Mus musculus"),
    "rn6":        ("Animalia", "Chordata", "Mammalia", "Rodentia", "Muridae", "Rattus", "Rattus norvegicus"),
    "criGri1":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Cricetidae", "Cricetulus", "Cricetulus griseus"),
    "mesAur1":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Cricetidae", "Mesocricetus", "Mesocricetus auratus"),
    "micOch1":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Cricetidae", "Microtus", "Microtus ochrogaster"),
    "cavPor3":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Caviidae", "Cavia", "Cavia porcellus"),
    "speTri2":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Sciuridae", "Ictidomys", "Ictidomys tridecemlineatus"),
    "octDeg1":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Octodontidae", "Octodon", "Octodon degus"),
    "chiLan1":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Chinchillidae", "Chinchilla", "Chinchilla lanigera"),
    "jacJac1":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Dipodidae", "Jaculus", "Jaculus jaculus"),
    "hetGla2":    ("Animalia", "Chordata", "Mammalia", "Rodentia", "Heterocephalidae", "Heterocephalus", "Heterocephalus glaber"),

    # Lagomorphs
    "oryCun2":    ("Animalia", "Chordata", "Mammalia", "Lagomorpha", "Leporidae", "Oryctolagus", "Oryctolagus cuniculus"),
    "ochPri3":    ("Animalia", "Chordata", "Mammalia", "Lagomorpha", "Ochotonidae", "Ochotona", "Ochotona princeps"),

    # Carnivores
    "canFam3":    ("Animalia", "Chordata", "Mammalia", "Carnivora", "Canidae", "Canis", "Canis lupus"),
    "felCat8":    ("Animalia", "Chordata", "Mammalia", "Carnivora", "Felidae", "Felis", "Felis catus"),
    "musFur1":    ("Animalia", "Chordata", "Mammalia", "Carnivora", "Mustelidae", "Mustela", "Mustela putorius"),
    "ailMel1":    ("Animalia", "Chordata", "Mammalia", "Carnivora", "Ursidae", "Ailuropoda", "Ailuropoda melanoleuca"),
    "odoRosDiv1": ("Animalia", "Chordata", "Mammalia", "Carnivora", "Odobenidae", "Odobenus", "Odobenus rosmarus"),
    "lepWed1":    ("Animalia", "Chordata", "Mammalia", "Carnivora", "Phocidae", "Leptonychotes", "Leptonychotes weddellii"),

    # Bats
    "pteAle1":    ("Animalia", "Chordata", "Mammalia", "Chiroptera", "Pteropodidae", "Pteropus", "Pteropus alecto"),
    "pteVam1":    ("Animalia", "Chordata", "Mammalia", "Chiroptera", "Pteropodidae", "Pteropus", "Pteropus vampyrus"),
    "myoLuc2":    ("Animalia", "Chordata", "Mammalia", "Chiroptera", "Vespertilionidae", "Myotis", "Myotis lucifugus"),
    "myoDav1":    ("Animalia", "Chordata", "Mammalia", "Chiroptera", "Vespertilionidae", "Myotis", "Myotis davidii"),
    "eptFus1":    ("Animalia", "Chordata", "Mammalia", "Chiroptera", "Vespertilionidae", "Eptesicus", "Eptesicus fuscus"),

    # Perissodactyls
    "equCab2":    ("Animalia", "Chordata", "Mammalia", "Perissodactyla", "Equidae", "Equus", "Equus caballus"),
    "cerSim1":    ("Animalia", "Chordata", "Mammalia", "Perissodactyla", "Rhinocerotidae", "Ceratotherium", "Ceratotherium simum"),

    # Artiodactyls (non-cetacea)
    "bosTau8":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Bovidae", "Bos", "Bos taurus"),
    "oviAri3":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Bovidae", "Ovis", "Ovis aries"),
    "capHir1":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Bovidae", "Capra", "Capra hircus"),
    "panHod1":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Bovidae", "Pantholops", "Pantholops hodgsonii"),
    "susScr3":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Suidae", "Sus", "Sus scrofa"),
    "vicPac2":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Camelidae", "Vicugna", "Vicugna pacos"),
    "camFer1":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Camelidae", "Camelus", "Camelus ferus"),

    # Cetaceans (modern taxonomy puts them within Cetartiodactyla)
    "turTru2":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Delphinidae", "Tursiops", "Tursiops truncatus"),
    "orcOrc1":    ("Animalia", "Chordata", "Mammalia", "Artiodactyla", "Delphinidae", "Orcinus", "Orcinus orca"),

    # Insectivores
    "sorAra2":    ("Animalia", "Chordata", "Mammalia", "Eulipotyphla", "Soricidae", "Sorex", "Sorex araneus"),
    "eriEur2":    ("Animalia", "Chordata", "Mammalia", "Eulipotyphla", "Erinaceidae", "Erinaceus", "Erinaceus europaeus"),
    "conCri1":    ("Animalia", "Chordata", "Mammalia", "Eulipotyphla", "Talpidae", "Condylura", "Condylura cristata"),

    # Afrotheria
    "loxAfr3":    ("Animalia", "Chordata", "Mammalia", "Proboscidea", "Elephantidae", "Loxodonta", "Loxodonta africana"),
    "triMan1":    ("Animalia", "Chordata", "Mammalia", "Sirenia", "Trichechidae", "Trichechus", "Trichechus manatus"),
    "echTel2":    ("Animalia", "Chordata", "Mammalia", "Afrosoricida", "Tenrecidae", "Echinops", "Echinops telfairi"),
    "chrAsi1":    ("Animalia", "Chordata", "Mammalia", "Afrosoricida", "Chrysochloridae", "Chrysochloris", "Chrysochloris asiatica"),
    "eleEdw1":    ("Animalia", "Chordata", "Mammalia", "Macroscelidea", "Macroscelididae", "Elephantulus", "Elephantulus edwardii"),
    "oryAfe1":    ("Animalia", "Chordata", "Mammalia", "Tubulidentata", "Orycteropodidae", "Orycteropus", "Orycteropus afer"),

    # Xenarthra
    "dasNov3":    ("Animalia", "Chordata", "Mammalia", "Cingulata", "Dasypodidae", "Dasypus", "Dasypus novemcinctus"),

    # Marsupials
    "monDom5":    ("Animalia", "Chordata", "Mammalia", "Didelphimorphia", "Didelphidae", "Monodelphis", "Monodelphis domestica"),
    "sarHar1":    ("Animalia", "Chordata", "Mammalia", "Dasyuromorphia", "Dasyuridae", "Sarcophilus", "Sarcophilus harrisii"),
    "macEug2":    ("Animalia", "Chordata", "Mammalia", "Diprotodontia", "Macropodidae", "Macropus", "Macropus eugenii"),

    # Monotremes
    "ornAna1":    ("Animalia", "Chordata", "Mammalia", "Monotremata", "Ornithorhynchidae", "Ornithorhynchus", "Ornithorhynchus anatinus"),

    # Birds (Aves)
    "galGal4":    ("Animalia", "Chordata", "Aves", "Galliformes", "Phasianidae", "Gallus", "Gallus gallus"),
    "melGal1":    ("Animalia", "Chordata", "Aves", "Galliformes", "Phasianidae", "Meleagris", "Meleagris gallopavo"),
    "anaPla1":    ("Animalia", "Chordata", "Aves", "Anseriformes", "Anatidae", "Anas", "Anas platyrhynchos"),
    "taeGut2":    ("Animalia", "Chordata", "Aves", "Passeriformes", "Estrildidae", "Taeniopygia", "Taeniopygia guttata"),
    "geoFor1":    ("Animalia", "Chordata", "Aves", "Passeriformes", "Thraupidae", "Geospiza", "Geospiza fortis"),
    "zonAlb1":    ("Animalia", "Chordata", "Aves", "Passeriformes", "Passerellidae", "Zonotrichia", "Zonotrichia albicollis"),
    "ficAlb2":    ("Animalia", "Chordata", "Aves", "Passeriformes", "Muscicapidae", "Ficedula", "Ficedula albicollis"),
    "colLiv1":    ("Animalia", "Chordata", "Aves", "Columbiformes", "Columbidae", "Columba", "Columba livia"),
    "amaVit1":    ("Animalia", "Chordata", "Aves", "Psittaciformes", "Psittacidae", "Amazona", "Amazona vittata"),
    "araMac1":    ("Animalia", "Chordata", "Aves", "Psittaciformes", "Psittacidae", "Ara", "Ara macao"),
    "melUnd1":    ("Animalia", "Chordata", "Aves", "Psittaciformes", "Psittaculidae", "Melopsittacus", "Melopsittacus undulatus"),
    "falPer1":    ("Animalia", "Chordata", "Aves", "Falconiformes", "Falconidae", "Falco", "Falco peregrinus"),
    "falChe1":    ("Animalia", "Chordata", "Aves", "Falconiformes", "Falconidae", "Falco", "Falco cherrug"),
    "pseHum1":    ("Animalia", "Chordata", "Aves", "Passeriformes", "Paridae", "Pseudopodoces", "Pseudopodoces humilis"),

    # Reptiles
    "allMis1":    ("Animalia", "Chordata", "Reptilia", "Crocodilia", "Alligatoridae", "Alligator", "Alligator mississippiensis"),
    "chrPic2":    ("Animalia", "Chordata", "Reptilia", "Testudines", "Emydidae", "Chrysemys", "Chrysemys picta"),
    "cheMyd1":    ("Animalia", "Chordata", "Reptilia", "Testudines", "Cheloniidae", "Chelonia", "Chelonia mydas"),
    "pelSin1":    ("Animalia", "Chordata", "Reptilia", "Testudines", "Trionychidae", "Pelodiscus", "Pelodiscus sinensis"),
    "apaSpi1":    ("Animalia", "Chordata", "Reptilia", "Testudines", "Trionychidae", "Apalone", "Apalone spinifera"),
    "anoCar2":    ("Animalia", "Chordata", "Reptilia", "Squamata", "Dactyloidae", "Anolis", "Anolis carolinensis"),

    # Amphibians
    "xenTro7":    ("Animalia", "Chordata", "Amphibia", "Anura", "Pipidae", "Xenopus", "Xenopus tropicalis"),

    # Coelacanth (lobe-finned fish)
    "latCha1":    ("Animalia", "Chordata", "Sarcopterygii", "Coelacanthiformes", "Latimeriidae", "Latimeria", "Latimeria chalumnae"),

    # Ray-finned fish
    "lepOcu1":    ("Animalia", "Chordata", "Actinopterygii", "Lepisosteiformes", "Lepisosteidae", "Lepisosteus", "Lepisosteus oculatus"),
    "danRer10":   ("Animalia", "Chordata", "Actinopterygii", "Cypriniformes", "Cyprinidae", "Danio", "Danio rerio"),
    "astMex1":    ("Animalia", "Chordata", "Actinopterygii", "Characiformes", "Characidae", "Astyanax", "Astyanax mexicanus"),
    "gadMor1":    ("Animalia", "Chordata", "Actinopterygii", "Gadiformes", "Gadidae", "Gadus", "Gadus morhua"),
    "oryLat2":    ("Animalia", "Chordata", "Actinopterygii", "Beloniformes", "Adrianichthyidae", "Oryzias", "Oryzias latipes"),
    "gasAcu1":    ("Animalia", "Chordata", "Actinopterygii", "Gasterosteiformes", "Gasterosteidae", "Gasterosteus", "Gasterosteus aculeatus"),
    "tetNig2":    ("Animalia", "Chordata", "Actinopterygii", "Tetraodontiformes", "Tetraodontidae", "Tetraodon", "Tetraodon nigroviridis"),
    "fr3":        ("Animalia", "Chordata", "Actinopterygii", "Tetraodontiformes", "Tetraodontidae", "Takifugu", "Takifugu rubripes"),
    "takFla1":    ("Animalia", "Chordata", "Actinopterygii", "Tetraodontiformes", "Tetraodontidae", "Takifugu", "Takifugu flavidus"),
    "xipMac1":    ("Animalia", "Chordata", "Actinopterygii", "Cyprinodontiformes", "Poeciliidae", "Xiphophorus", "Xiphophorus maculatus"),
    "oreNil2":    ("Animalia", "Chordata", "Actinopterygii", "Cichliformes", "Cichlidae", "Oreochromis", "Oreochromis niloticus"),
    "mayZeb1":    ("Animalia", "Chordata", "Actinopterygii", "Cichliformes", "Cichlidae", "Maylandia", "Maylandia zebra"),
    "punNye1":    ("Animalia", "Chordata", "Actinopterygii", "Cichliformes", "Cichlidae", "Pundamilia", "Pundamilia nyererei"),
    "hapBur1":    ("Animalia", "Chordata", "Actinopterygii", "Cichliformes", "Cichlidae", "Astatotilapia", "Astatotilapia burtoni"),
    "neoBri1":    ("Animalia", "Chordata", "Actinopterygii", "Cichliformes", "Cichlidae", "Neolamprologus", "Neolamprologus brichardi"),

    # Lamprey (jawless fish)
    "petMar2":    ("Animalia", "Chordata", "Hyperoartia", "Petromyzontiformes", "Petromyzontidae", "Petromyzon", "Petromyzon marinus"),
}


def build_phylotag(taxonomy_tuple) -> str:
    """Construct a Greengenes-style phylotag string in Evo2's pretraining format."""
    k, p, c, o, f, g, s = taxonomy_tuple
    s_underscore = s.replace(" ", "_")
    return (
        f"|D__{k.upper()};P__{p.upper()};C__{c.upper()};"
        f"O__{o.upper()};F__{f.upper()};G__{g.upper()};"
        f"S__{s_underscore.upper()}|"
    )


PHYLOTAGS: dict[str, str] = {asm: build_phylotag(tax) for asm, tax in TAXONOMY.items()}
HUMAN_PHYLOTAG: str = PHYLOTAGS["hg38"]


# Primate assemblies to exclude (per GPN-MSA finding: too-close species hurt VEP)
PRIMATE_ASSEMBLIES = {
    "panTro4", "gorGor3", "ponAbe2", "nomLeu3",  # apes
    "rheMac3", "macFas5", "papAnu2", "chlSab2",  # old world monkeys
    "calJac3", "saiBol1",                         # new world monkeys
    "otoGar3",                                    # bushbaby (tarsier-like)
}


def select_n_stratified(
    n: int,
    available: set[str] = None,
    exclude_primates: bool = True,
) -> list[str]:
    """Select N species maximally stratified across evolutionary time.

    Uses log-time bins to give equal weight across the phylogenetic tree.
    By default excludes primates (per GPN-MSA finding that close species hurt VEP).
    Returns list of common names (sorted by divergence time).
    """
    import math

    species = [
        (asm, name, mya) for asm, (name, mya) in SPECIES_DIVERGENCE.items()
        if (available is None or asm in available)
        and (not exclude_primates or asm not in PRIMATE_ASSEMBLIES)
    ]
    species.sort(key=lambda x: x[2])  # by divergence time

    if n >= len(species):
        return [s[1] for s in species]
    if n == 0:
        return []
    if n == 1:
        return [species[len(species) // 2][1]]

    # Greedy max-min on log(divergence time)
    log_times = [math.log(s[2]) for s in species]
    min_t, max_t = log_times[0], log_times[-1]

    # Generate N target points evenly spaced on log scale
    targets = [min_t + (max_t - min_t) * i / (n - 1) for i in range(n)]

    # For each target, find the closest species (by log time) not yet picked
    selected_idx = set()
    for t in targets:
        best = None
        best_dist = float("inf")
        for i, lt in enumerate(log_times):
            if i in selected_idx:
                continue
            d = abs(lt - t)
            if d < best_dist:
                best = i
                best_dist = d
        if best is not None:
            selected_idx.add(best)

    selected = sorted(selected_idx)
    return [species[i][1] for i in selected]


def select_n_stratified_assemblies(
    n: int,
    available: set[str] | None = None,
    exclude_primates: bool = True,
) -> list[str]:
    """Same as select_n_stratified but returns assembly IDs (e.g. 'mm10') instead of common names.

    Used by the per-variant adaptive WGA-ICL path: at each locus, pass the set of
    assemblies that actually have alignment coverage, and get back up to N picks
    that maximize phylogenetic spread.
    """
    import math

    species = [
        (asm, name, mya) for asm, (name, mya) in SPECIES_DIVERGENCE.items()
        if (available is None or asm in available)
        and (not exclude_primates or asm not in PRIMATE_ASSEMBLIES)
    ]
    species.sort(key=lambda x: x[2])  # by divergence time

    if n >= len(species):
        return [s[0] for s in species]
    if n == 0:
        return []
    if n == 1:
        return [species[len(species) // 2][0]]

    log_times = [math.log(s[2]) for s in species]
    min_t, max_t = log_times[0], log_times[-1]
    targets = [min_t + (max_t - min_t) * i / (n - 1) for i in range(n)]

    selected_idx: set[int] = set()
    for t in targets:
        best = None
        best_dist = float("inf")
        for i, lt in enumerate(log_times):
            if i in selected_idx:
                continue
            d = abs(lt - t)
            if d < best_dist:
                best = i
                best_dist = d
        if best is not None:
            selected_idx.add(best)

    return [species[i][0] for i in sorted(selected_idx)]


# Convenience: full set of non-primate assemblies in the multiz100way phylogeny
NON_PRIMATE_ASSEMBLIES: set[str] = {
    asm for asm in SPECIES_DIVERGENCE if asm not in PRIMATE_ASSEMBLIES
}


# ─── Species-pool "resolutions" for the WGA-ICL context ──────────────────────
# Each pool restricts the adaptive per-variant species selection to a specific
# phylogenetic timescale / ANI regime, used to test whether different VEP tasks
# benefit from different resolutions:
#   primate    — closest species, high ANI, expected best for regulatory /
#                common-trait variants (per GPN-Star timescale-by-task finding).
#   mammal     — non-primate mammals (85-190 Mya), moderate ANI, expected best
#                for non-coding and regulatory variants.
#   vertebrate — all non-primates (85-500 Mya), low ANI, expected best for
#                coding variants where purifying selection is strong and
#                distant homology still carries signal. Current default.
MAMMAL_ASSEMBLIES: set[str] = {
    asm for asm, (_, mya) in SPECIES_DIVERGENCE.items()
    if mya <= 200 and asm not in PRIMATE_ASSEMBLIES
}

SPECIES_POOLS: dict[str, set[str]] = {
    "primate":    set(PRIMATE_ASSEMBLIES),
    "mammal":     MAMMAL_ASSEMBLIES,
    "vertebrate": NON_PRIMATE_ASSEMBLIES,
}


if __name__ == "__main__":
    import sys
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    selected = select_n_stratified(n)
    print(f"Selected {len(selected)} species for n={n}:")
    for name in selected:
        # Find divergence time
        for asm, (sp_name, mya) in SPECIES_DIVERGENCE.items():
            if sp_name == name:
                print(f"  {name:<30} {mya} Mya")
                break
