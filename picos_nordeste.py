import json
import re
import unicodedata

def slugify(texto):
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    texto = re.sub(r"[^a-zA-Z0-9\s-]", "", texto).lower()
    return re.sub(r"[\s_-]+", "-", texto).strip("-")

CATALOGO_SURFGURU_NORDESTE = {
    "RN": {
        "estado": "Rio Grande do Norte",
        "municipios": {
            "Baía Formosa": [
                "Praia da Cotia", "Praia da Reserva", "Praia da Cacimba",
                "Praia do Porto", "Praia do Sagi", "Praia de Bacopari",
            ],
            "Caiçara do Norte": [
                "Praia da Ponta dos Três Irmãos", "Praia de Caiçara do Norte",
            ],
            "Canguaretama": ["Praia da Barra de Cunhaú"],
            "Ceará-Mirim": ["Praia Jacumã", "Praia Muriú", "Praia Prainha"],
            "Extremoz": [
                "Praia Genipabu", "Praia Graçandu", "Praia Pitangui", "Praia Santa Rita",
            ],
            "Galinhos": ["Praia Galinhos", "Praia Galos"],
            "Guamaré": ["Urca do Minhoto", "Praia do Minhoto"],
            "Maxaranguape": [
                "Praia Cabo de São Roque", "Praia da Ponta do Coco",
                "Praia Maracajaú", "Praia Maxaranguape", "Praia Ponta Gorda",
            ],
            "Nísia Floresta": ["Praia Búzios", "Praia Rio Doce", "Praia Tabatinga"],
            "Parnamirim": ["Praia do Cotovelo", "Praia Pium"],
            "Pedra Grande": ["Praia Enxu Queimado"],
            "Rio do Fogo": [
                "Praia da Barra do Punaú", "Praia Pititinga",
                "Praia Rio do Fogo", "Praia Zumbi",
            ],
            "Senador Georgino Avelino": ["Praia Guaraíras"],
            "São Bento do Norte": ["Praia de São Bento do Norte"],
            "São Miguel do Gostoso": [
                "Praia Tourinhos", "Praia do Marco",
                "Praia dos Morros", "Praia São Miguel do Gostoso",
            ],
            "Tibau do Sul": [
                "Praia da Cacimbinha", "Praia da Pipa", "Praia do Amor",
                "Praia do Curral", "Praia do Madeiro", "Praia Sibaúma",
            ],
            "Touros": [
                "Praia da Lagoa do Sal", "Praia das Garças", "Praia de Carnaubinha",
                "Praia de Perobas", "Praia do Cajueiro", "Praia do Calcanhar",
                "Praia Monte Alegre", "Praia Ponta do Santo Cristo",
                "Praia São José de Touros", "Praia Touros",
            ],
        },
        "oceanicas_sem_pico": [
            "Areia Branca", "Grossos", "Macau", "Porto do Mangue", "Tibau",
        ],
    },
    "PB": {
        "estado": "Paraíba",
        "municipios": {
            "João Pessoa": [
                "Praia Barra de Gramame", "Praia da Penha", "Praia do Bessa",
                "Praia do Cabo Branco", "Praia do Sol", "Praia Jacarapé",
                "Praia Ponta do Seixas",
            ],
            "Baía da Traição": [
                "Praia Baía da Traição", "Praia das Cardosas",
                "Praia das Trincheiras", "Praia de Jerimum", "Praia do Forte",
            ],
            "Cabedelo": [
                "Praia de Miramar", "Praia Intermares", "Praia Ponta de Campina",
            ],
            "Conde": [
                "Praia Barra do Gramame", "Praia da Arapuca",
                "Praia de Coqueirinho", "Praia de Tabatinga", "Praia Tambaba",
            ],
            "Lucena": [
                "Praia Bom Sucesso", "Praia Gameleira", "Praia Lucena", "Praia Fagundes",
            ],
            "Mataraca": [
                "Praia Barra de Camaratuba", "Praia Guaju", "Praia Pavuna",
            ],
            "Pitimbu": ["Praia Barra do Abiaí", "Praia Bela"],
            "Rio Tinto": [
                "Praia Campina", "Praia do Oiteiro", "Praia Mamanguape", "Praia Miriri",
            ],
        },
    },
    "PE": {
        "estado": "Pernambuco",
        "municipios": {
            "Recife": ["Praia Boa Viagem", "Praia Pina"],
            "Barreiros": ["Praia do Porto", "Praia Várzea do Una"],
            "Cabo de Santo Agostinho": [
                "Praia Calhetas", "Praia Gaibu", "Praia Itapuama", "Praia Paiva",
                "Praia Enseada dos Corais", "Praia Nordestão", "Praia Pedra do Xaréu",
            ],
            "Goiana": ["Praia Carne de Vaca"],
            "Ilha de Itamaracá": [
                "Praia de Jaguaribe", "Praia do Forte Orange", "Praia Pilar",
            ],
            "Ipojuca": [
                "Porto de Suape", "Praia de Maracaípe", "Praia de Muro Alto",
                "Praia do Borete", "Praia do Cupe", "Praia Serrambi",
                "Praia Pontal de Maracaípe", "Porto de Galinhas",
            ],
            "Jaboatão dos Guararapes": ["Praia Candeias", "Praia Piedade"],
            "Olinda": ["Praia Bairro Novo", "Praia Del Chifre"],
            "Paulista": [
                "Praia da Conceição", "Praia de Maria Farinha",
                "Praia Pau Amarelo", "Praia do Janga",
            ],
            "Sirinhaém": ["Ilha de Santo Aleixo", "Praia Barra de Sirinhaém"],
            "São José da Coroa Grande": ["Praia São José"],
            "Tamandaré": ["Praia dos Carneiros", "Praia Tamandaré"],
            "Fernando de Noronha": [
                "Ampesca", "Baía do Porcos", "Baía dos Golfinhos", "Enseada do Portão",
                "Praia Abras", "Praia Cacimba do Padre", "Praia da Biboca",
                "Praia Conceição", "Praia da Quixaba", "Praia do Americano",
                "Praia do Atalaia", "Praia do Bode", "Praia do Boldro",
                "Praia do Cachorro", "Praia do Meio", "Praia do Porto",
                "Praia do Sancho", "Praia Baía do Sueste", "Praia do Leão",
                "Praia Enseada da Caieira",
            ],
        },
    },
    "AL": {
        "estado": "Alagoas",
        "municipios": {
            "Maceió": [
                "Praia Cruz das Almas", "Praia da Avenida", "Praia da Sereia",
                "Praia do Sobral", "Praia Garça Torta", "Praia Ipioca",
                "Praia Jacarecica", "Praia Jatiúca", "Praia Pajuçara",
                "Praia Pontal da Barra", "Praia Riacho Doce",
            ],
            "Barra de Santo Antônio": ["Praia Carro Quebrado", "Praia Tabuba"],
            "Barra de São Miguel": ["Praia Barra de São Miguel"],
            "Coruripe": [
                "Praia Barra do Poxim", "Praia da Lagoa do Pau",
                "Praia Miaí de Cima", "Praia Pontal de Coruripe",
            ],
            "Feliz Deserto": ["Praia do Japu"],
            "Japaratinga": ["Praia Barreiras do Boqueirão", "Praia do Pontal"],
            "Jequiá da Praia": [
                "Praia da Lagoa Azeda", "Praia do Gunga", "Praia Dunas de Marapé",
            ],
            "Maragogi": ["Praia Ponta de Mangue"],
            "Marechal Deodoro": ["Praia do Francês"],
            "Paripueira": ["Sonho Verde"],
            "Passo de Camaragibe": ["Praia do Marceneiro", "Praia do Morro"],
            "Piaçabuçu": ["Praia do Pontal do Peba"],
            "Porto de Pedras": ["Praia do Patacho", "Praia Tatuamunha"],
        },
    },
    "SE": {
        "estado": "Sergipe",
        "municipios": {
            "Aracaju": [
                "Praia Aruana", "Praia Atalaia", "Praia do Meio",
                "Praia do Mosqueiro", "Praia do Refúgio",
                "Praia dos Artistas", "Praia Orla Pôr do Sol",
            ],
            "Barra dos Coqueiros": ["Praia Atalaia Nova", "Praia Jatobá"],
            "Brejo Grande": ["Praia Arambipe"],
            "Estância": ["Praia de Abaís", "Praia do Saco"],
            "Pacatuba": ["Praia Ponta do Mangue"],
            "Pirambu": ["Praia Pirambu"],
        },
    },
    "BA": {
        "estado": "Bahia",
        "municipios": {
            "Salvador": [
                "Praia Amaralina", "Praia Barravento", "Praia Boca do Rio",
                "Praia da Armação", "Praia da Paciência", "Praia de Catussaba",
                "Praia Itapuã", "Praia Jaguaribe", "Praia Stella Maris",
                "Praia do Corsário", "Praia Flamengo", "Praia Rio Vermelho",
                "Praia Farol da Barra", "Praia Jardim de Alah",
                "Praia Jardim dos Namorados", "Praia Ondina", "Praia Pituba",
                "Praia Porto da Barra", "Praia Terceira Ponte",
            ],
            "Alcobaça": ["Praia Alcobaça", "Praia Coqueiro"],
            "Belmonte": [
                "Praia da Barra", "Praia de Mogiquicaba", "Praia do Garuzaú",
                "Praia do Mar Moreno", "Praia do Norte",
            ],
            "Cairu": [
                "Praia Cueira", "Praia do Forte", "Praia do Pontal",
                "Praia Moreré", "Praia Primeira Praia", "Praia Quarta Praia",
            ],
            "Camaçari": [
                "Praia Arembepe", "Praia Busca Vida", "Praia da Barra do Jacuípe",
                "Praia de Guarajuba", "Praia de Jauá", "Praia Genipabu",
                "Praia Interlagos", "Praia Itacimirim",
            ],
            "Canavieiras": [
                "Praia Barra Velha", "Praia da Costa",
                "Praia do Atalaia", "Praia do Norte",
            ],
            "Caravelas": ["Praia da Barra Nova", "Praia da Ponta da Baleia"],
            "Conde": [
                "Praia Barra do Itariri", "Praia Costa Azul",
                "Praia de Mangue Seco", "Praia Siribinha", "Praia Sítio do Conde",
            ],
            "Entre Rios": [
                "Praia Massarandupió", "Praia Porto de Sauípe", "Praia Subaúma",
            ],
            "Esplanada": ["Praia Baixio"],
            "Igrapiúna": ["Ilha de Quiepe"],
            "Ilhéus": [
                "Praia Back Door", "Praia Batuba", "Praia da Avenida",
                "Praia do Malhado", "Praia do Miache", "Praia do Norte",
                "Praia do Sul", "Praia dos Milionários", "Praia Juerana",
                "Praia Mamoã", "Praia Ponta da Tulha", "Praia Ponta do Ramo",
                "Praia São Miguel",
            ],
            "Itacaré": [
                "Recife Corais", "Praia Camboinha", "Praia do Costa",
                "Praia do Pontal", "Praia do Resende", "Praia do Ribeira",
                "Praia Engenhoca", "Praia Havaizinho", "Praia Itacarezinho",
                "Praia Jeribucaçu", "Praia Piracanga", "Praia Prainha",
                "Praia São José", "Praia Tiririca",
            ],
            "Ituberá": ["Praia Barra do Serinhaém", "Praia Pratigi"],
            "Jaguaripe": [
                "Praia Barra do Jiquiriçá", "Praia Ponta do Garcez", "Praia Pontinha",
            ],
            "Jandaíra": ["Praia Costa Azul", "Praia do Coqueiro", "Praia Mangue Seco"],
            "Lauro de Freitas": [
                "Praia do Buraquinho", "Praia Ipitanga", "Praia Villas do Atlântico",
            ],
            "Maraú": [
                "Praia Cassange", "Praia da Barra Grande", "Praia da Bombaça",
                "Praia dos Algodões", "Praia Ponta do Mutá", "Praia Saquaíra",
                "Praia Taipus de Fora", "Praia Três Coqueiros",
            ],
            "Mata de São João": [
                "Praia Costa do Sauípe", "Praia de Imbassaí", "Praia de Pedra Grande",
                "Praia de Santo Antônio", "Praia do Forte", "Praia do Lord",
                "Praia Subaúma",
            ],
            "Mucuri": ["Praia Costa Dourada", "Praia Jacutinga", "Praia Mucuri"],
            "Nilo Peçanha": ["Praia do Pontal"],
            "Nova Viçosa": [
                "Ilha da Coroa Vermelha", "Praia Barra Velha",
                "Praia Costa do Atlântico", "Praia Lugar Comum",
            ],
            "Porto Seguro": [
                "Praia Apaga Fogo", "Praia Barra do Rio dos Frades",
                "Praia da Barra de Caraíva", "Praia de Itacimirim",
                "Praia do Mucugê", "Praia do Rio Verde",
                "Praia dos Pescadores", "Praia Taípe",
            ],
            "Prado": [
                "Praia da Barra", "Praia da Barra do Caí", "Praia da Japara Mirim",
                "Praia da Paixão", "Praia das Ostras", "Praia do Tororão",
                "Praia Mestre Charles", "Praia Novo Prado",
            ],
            "Santa Cruz Cabrália": [
                "Praia Arakakaí", "Praia da Coroa Vermelha",
                "Praia do Guaiú", "Praia Mutari",
            ],
            "Una": ["Praia Acuípe", "Praia de Comandatuba", "Praia Itapororoca"],
            "Uruçuca": ["Praia do Pompilho", "Praia do Sargi", "Praia Pé de Serra"],
            "Valença": ["Praia da Ponta do Curral", "Praia Guaibim", "Praia Taquari"],
            "Vera Cruz": [
                "Praia Barra do Gil", "Praia Barra do Pote", "Praia Cacha Pregos",
                "Praia da Conceição", "Praia da Coroa", "Praia da Penha",
                "Praia de Acapulco", "Praia de Barra Grande", "Praia de Paratinga",
                "Praia Enseada do Arauá", "Praia Ilha do Sol",
            ],
        },
    },
    "PI": {
        "estado": "Piauí",
        "municipios": {
            "Cajueiro da Praia": ["Praia Barra Grande", "Praia da Barrinha"],
            "Ilha Grande": ["Praia de Ilha Grande"],
            "Luís Correia": [
                "Praia de Atalaia", "Praia de Maramar", "Praia do Arrombado",
                "Praia do Coqueiro", "Praia Itaqui",
            ],
            "Parnaíba": ["Praia Canto do Vieira", "Praia Pedra do Sal"],
        },
    },
    "MA": {
        "estado": "Maranhão",
        "municipios": {
            "São Luís": [
                "Praia de Olho d'Água", "Praia de Ponta da Areia",
                "Praia de São Marcos", "Praia do Caolho",
            ],
            "Alcântara": [
                "Praia da Barra de Canelatiua", "Praia da Ponta do Lago",
                "Praia de Mamuna", "Praia de Tapirei", "Praia dos Perus",
            ],
            "Apicum-Açu": ["Ilha dos Lençóis"],
            "Araioses": [
                "Ilha do Caju", "Praia dos Poldros", "Praia do Farol", "Praia do Meio",
            ],
            "Barreirinhas": [
                "Praia da Capivara", "Praia de Caburé",
                "Praia de Pequenos Lençóis", "Praia Guajiru",
            ],
            "Carutapera": ["Praia do Sardinha"],
            "Cedral": ["Praia de Pericaua", "Praia do Barreirão"],
            "Cururupu": ["Ilha Cacacueira", "Ilha dos Lençóis", "Ilha Mirinzal"],
            "Cândido Mendes": ["Ilha Apeuzinho", "Praia Grande"],
            "Godofredo Viana": ["Praia de Japó"],
            "Humberto de Campos": ["Ilha de Santana"],
            "Icatu": ["Ilha Carrapatal", "Praia do Povoado de Prainha"],
            "Paulino Neves": ["Praia de Paulino Neves"],
            "Primeira Cruz": ["Praia de Atins"],
            "Raposa": ["Praia de Carimã"],
            "Santo Amaro do Maranhão": [
                "Praia da Barra do Rio Alegre", "Praia do Bonzinho", "Praia Travosa",
            ],
            "São José de Ribamar": [
                "Praia de Araçagy", "Praia de Panaquatira", "Praia do Meio",
            ],
            "Turiaçu": ["Ilha de Tamanduá"],
            "Tutóia": ["Ilha Grande Santa Isabel"],
        },
    },
}


def obter_todos_os_picos(uf=None, incluir_oceanicas=False):
    resultado = []
    ufs = [uf.upper()] if uf else CATALOGO_SURFGURU_NORDESTE.keys()

    for sigla in ufs:
        dados = CATALOGO_SURFGURU_NORDESTE.get(sigla)
        if not dados:
            continue
        for municipio, picos in dados["municipios"].items():
            for nome in picos:
                resultado.append({
                    "uf": sigla,
                    "estado": dados["estado"],
                    "municipio": municipio,
                    "nome": nome,
                    "slug": slugify(f"{sigla}-{municipio}-{nome}"),
                    "tipo": "praia",
                })
        if incluir_oceanicas:
            for municipio in dados.get("oceanicas_sem_pico", []):
                resultado.append({
                    "uf": sigla,
                    "estado": dados["estado"],
                    "municipio": municipio,
                    "nome": f"Previsão Oceânica ({municipio})",
                    "slug": slugify(f"{sigla}-{municipio}-oceanica"),
                    "tipo": "oceanica",
                })
    return resultado


if __name__ == "__main__":
    picos = obter_todos_os_picos()
    print("=== RESUMO DO CATÁLOGO ===")
    for uf, dados in CATALOGO_SURFGURU_NORDESTE.items():
        qtd = sum(len(v) for v in dados["municipios"].values())
        print(f"  {uf}: {qtd} picos")
    print(f"TOTAL: {len(picos)} picos nomeados")

    with open("picos_nordeste.json", "w", encoding="utf-8") as f:
        json.dump(picos, f, ensure_ascii=False, indent=2)
    print("Arquivo picos_nordeste.json gerado com sucesso!")
