"""City adapters. Adding a city = adding a package here and an entry in CITIES."""

from sources.cities.abilene import payments as abilene
from sources.cities.amarillo import payments as amarillo
from sources.cities.arlington import payments as arlington
from sources.cities.austin import payments as austin
from sources.cities.belton import payments as belton
from sources.cities.brady import payments as brady
from sources.cities.college_station import payments as college_station
from sources.cities.corpus_christi import payments as corpus_christi
from sources.cities.dallas import payments as dallas
from sources.cities.desoto import payments as desoto
from sources.cities.el_campo import payments as el_campo
from sources.cities.fort_worth import payments as fort_worth
from sources.cities.fredericksburg import payments as fredericksburg
from sources.cities.georgetown import payments as georgetown
from sources.cities.granbury import payments as granbury
from sources.cities.houston import payments as houston
from sources.cities.hutto import payments as hutto
from sources.cities.kerrville import payments as kerrville
from sources.cities.liberty import payments as liberty
from sources.cities.lufkin import payments as lufkin
from sources.cities.midland import payments as midland
from sources.cities.monahans import payments as monahans
from sources.cities.new_braunfels import payments as new_braunfels
from sources.cities.pampa import payments as pampa
from sources.cities.pharr import payments as pharr
from sources.cities.richwood import payments as richwood
from sources.cities.round_rock import payments as round_rock
from sources.cities.san_antonio import payments as san_antonio
from sources.cities.south_padre_island import payments as south_padre_island
from sources.cities.troup import payments as troup
from sources.cities.van import payments as van
from sources.cities.waco import payments as waco

# jurisdiction -> adapter module exposing RULES_PATH and
# load_city(raw_dir, rules=None, refresh=False) -> core.totals.CityPayments
CITIES = {"round_rock": round_rock, "austin": austin, "houston": houston, "dallas": dallas,
          "fort_worth": fort_worth, "waco": waco, "corpus_christi": corpus_christi,
          "amarillo": amarillo, "midland": midland, "san_antonio": san_antonio,
          "fredericksburg": fredericksburg, "abilene": abilene,
          "arlington": arlington, "college_station": college_station,
          "new_braunfels": new_braunfels, "el_campo": el_campo,
          "kerrville": kerrville, "liberty": liberty, "georgetown": georgetown, "granbury": granbury,
          "monahans": monahans, "van": van, "pampa": pampa, "belton": belton,
          "south_padre_island": south_padre_island, "troup": troup,
          "desoto": desoto, "lufkin": lufkin, "richwood": richwood,
          "brady": brady, "pharr": pharr, "hutto": hutto}
