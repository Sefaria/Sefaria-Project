# External sites and apps using the Sefaria API

Production `web` service, all `api*` routes, **last 30 days** (to 2026-12-22). Source: Datadog APM, grouped by `@http.referrer_hostname`, with Sefaria's own domains excluded.

**Counts are sampled spans, not true request totals.** Datadog keeps only a sample of spans, and cached responses (Varnish/Cloudflare) never reach Django. Use them to rank sites, not as volumes. This list only covers calls made from a browser on another site. Server-side callers (scripts, backends, native apps) send no referrer and are listed by user agent at the end.

| Group | Sites | Sampled requests |
|---|---|---|
| Jewish learning sites, orgs and apps | 239 | 48,365 |
| Academic, libraries and institutions | 16 | 154 |
| Christian, Bible and other-faith sites | 37 | 732 |
| Personal, dev or unclear-purpose sites | 46 | 315 |
| Indie apps on hosting platforms (Lovable, Vercel, Netlify, GitHub Pages, …) | 335 | see below |
| _Excluded as noise_ | ~194 | localhost/IPs (19), search engines and spoofed `*.org` search referrers (27), embed sandboxes (20), platform pages (18), preview/staging deploys (64), unrelated or spam-looking (46) |


## Jewish learning sites, organizations and apps (239)

| Domain | Sampled requests | Hostnames seen |
|---|---|---|
| bethamidrash.org | 15,705 |  |
| kvod-harav.com | 11,028 |  |
| lishkod.app | 8,029 | gematria.lishkod.app |
| daf-yomi.com | 2,632 |  |
| comunidadjudiabogota.com | 1,552 |  |
| nachyomi.app | 959 |  |
| tsemach.dev | 905 | daf.tsemach.dev |
| seferreader.com | 819 |  |
| hevruta-ai.com | 693 |  |
| breslevlife.com | 633 |  |
| pocketkabbalah.com | 548 |  |
| hayom.app | 384 |  |
| aocr.org | 373 |  |
| marehmakom.org | 311 |  |
| yafutzu.org | 300 |  |
| rebbehub.org | 153 | app.rebbehub.org |
| shteig.ing | 147 | rambam.shteig.ing |
| thekotel.org | 140 |  |
| pealim.com | 134 |  |
| gemaraclarity.org | 125 |  |
| kesertorah.com | 102 |  |
| sugyanotes.com | 100 |  |
| kav-venaki.org | 98 |  |
| readnusach.com | 86 |  |
| bereishes.com | 77 |  |
| chazara.app | 68 |  |
| jewishcalendar.co.il | 68 |  |
| sofer.ai | 64 | app.sofer.ai |
| artscrollsearch.com | 63 |  |
| pshatgpt.com | 62 |  |
| tehillimunveiled.com | 60 | tehillimunveiled.org |
| mestehilims.fr | 58 |  |
| exegora.it | 56 |  |
| talmudsay.com | 54 |  |
| koltfila.co.il | 53 |  |
| otzar.org | 49 | tablet.otzar.org |
| dailyjewish.app | 47 |  |
| guematria.org | 46 |  |
| mishnetorah.org | 44 | app.mishnetorah.org |
| nt-wrks.xyz | 44 | openscroll.ink, openscroll.nt-wrks.xyz |
| oudev.org | 39 | alldaf-api.oudev.org, outorah.oudev.org |
| hatorahsheli.com | 38 |  |
| torahific.com | 37 |  |
| iyunos.org | 37 |  |
| sbmlive.com | 35 |  |
| aishdas.org | 35 |  |
| hebrewtransliterator.com | 33 |  |
| alldaf.org | 31 | api.alldaf.org |
| maran.tv | 31 |  |
| niguneidavid.com | 31 |  |
| goshnayim.com | 31 |  |
| hebrew-tools.org | 30 |  |
| themitzvahmovement.com | 30 |  |
| allparsha.org | 28 | api.allparsha.org |
| binata-ai.com | 26 |  |
| hebrewbooks.org | 26 | beta.hebrewbooks.org, hebrewbooks.ai |
| torahsphere.com | 25 |  |
| bavlidaf.com | 24 |  |
| kahal-masorti.org | 22 | tikkun.kahal-masorti.org |
| torah-ai.org | 22 |  |
| toratemetfreeware.com | 22 |  |
| destined4torah.com | 21 | app.destined4torah.com |
| svivat-limud-torah.co.il | 21 | app.svivat-limud-torah.co.il |
| chabadlibrary.org | 20 |  |
| chayenu.org | 20 |  |
| myrabbi.io | 20 |  |
| torademy.com | 20 |  |
| letstalktanya.org | 19 |  |
| yeshiva.org.il | 19 |  |
| lishna.app | 19 | lishna.org |
| italmud.com | 19 | italmud.org |
| jewishbookcase.com | 18 |  |
| sachaontaime.com | 18 |  |
| figsiddur.com | 17 |  |
| ladaat-bina.org | 17 |  |
| haderechstudy.com | 15 |  |
| dafsync.com | 14 |  |
| midrashmap.com | 14 |  |
| beit.org.br | 13 |  |
| hasfarim.org | 13 |  |
| hevruta.co.il | 13 | nativ.hevruta.co.il |
| ohel.tv | 13 |  |
| torahanytime.com | 13 |  |
| torahtrope.com | 13 |  |
| dafyomi.co.il | 13 |  |
| israelpedia.org | 12 |  |
| openseforim.org | 12 |  |
| kidsdafquest.com | 12 |  |
| jewia.fr | 11 |  |
| alhatorah.org | 11 | mg.alhatorah.org, shas.alhatorah.org, shulchanarukh.alhatorah.org |
| tefila.now | 10 |  |
| hebrewforaliyah.com | 9 |  |
| mekuravim.org.il | 9 |  |
| olamhalimud.com | 9 |  |
| 2halachot.org | 8 |  |
| lehavinst.com | 8 | calendar.lehavinst.com |
| ivritsuite.com | 8 |  |
| kaduri.biz | 8 |  |
| thetanachproject.org | 8 |  |
| koltefila.vip | 7 |  |
| hazanouth-marocaine.org | 7 | kriat.hazanouth-marocaine.org |
| yahrzeitminyan.com | 7 |  |
| dafyomi.co.uk | 6 |  |
| shemeshbegivon.com | 6 |  |
| ivelt.com | 6 |  |
| toraparatodos.com | 5 | app.toraparatodos.com |
| jewishlife.dev | 5 |  |
| korebatora.com | 5 |  |
| letanegb.com | 5 |  |
| maishiv.net | 5 |  |
| nerbot.net | 5 |  |
| reshit.app | 5 | online.reshit.app |
| parshamap.com | 5 |  |
| tora4me.com | 5 |  |
| weeklyportion.org | 5 |  |
| chabad.org | 5 |  |
| myshiurim.com | 5 | lein.myshiurim.com, mb.myshiurim.com |
| ahavatorah.fr | 4 |  |
| kavah.app | 4 |  |
| knowthetext.com | 4 |  |
| lehaim.fr | 4 |  |
| adifferentangle.ai | 4 | otzar.adifferentangle.ai |
| pirkei.com | 4 |  |
| ruhani.co.il | 4 |  |
| tanachproject.org | 4 |  |
| tehilimwall.org | 4 |  |
| todays-torah.com | 4 |  |
| toratchesed.co.il | 4 |  |
| tanachmap.com | 4 |  |
| shtim.us | 4 | book.shtim.us, learner.shtim.us |
| ateretyosef.org | 3 | app.ateretyosef.org |
| beiteliezer.com | 3 |  |
| kehilatyaacov.fr | 3 | dons.kehilatyaacov.fr |
| mehubarim.org.il | 3 |  |
| mishnah.online | 3 |  |
| myshnayimmikro.me | 3 |  |
| shas.app | 3 |  |
| shinantam.com | 3 |  |
| sugyai.net | 3 |  |
| thetorahpodcast.net | 3 |  |
| torah.cloud | 3 |  |
| imohel.com | 3 |  |
| limuda.co.il | 3 |  |
| responsa.co.il | 3 |  |
| tehilim.site | 3 |  |
| yeshiba.com | 3 |  |
| yomi.org.il | 3 |  |
| ashreinu.app | 2 |  |
| chalukashashasacademy.com | 2 |  |
| torah2go.org | 2 | club.torah2go.org |
| hakelim.com | 2 |  |
| hevanti.app | 2 |  |
| inner.org | 2 |  |
| kolhadaf.si | 2 |  |
| torahviviente.com | 2 | laparashadelasemana.torahviviente.com |
| limood.org.il | 2 |  |
| melachim.net | 2 |  |
| mishnaberurasummaries.com | 2 |  |
| mysynagogue.net | 2 |  |
| neshama.pro | 2 |  |
| play-tehilim.live | 2 |  |
| radbaz.com | 2 |  |
| tehillim119.org | 2 |  |
| powerjews.com | 2 | torahverse.powerjews.com |
| tropeonthego.com | 2 |  |
| hebcal.com | 2 |  |
| mishnahyomit.com | 2 |  |
| rambamexperience.com | 2 |  |
| seferscroll.com | 2 |  |
| shalomhaverim.org | 2 |  |
| tehilimforall.com | 2 |  |
| torah-laneshma.org | 2 |  |
| torah.it | 2 |  |
| yibrookline.org | 2 |  |
| zichru.com | 2 |  |
| yeshiva.it | 2 |  |
| sinaipress.org | 2 | yomi.sinaipress.org |
| daf-ru.com | 2 |  |
| hitatrambam.com | 2 |  |
| achiyayeda.org | 1 |  |
| afeka-synagogue.com | 1 |  |
| beitmescany.com.br | 1 |  |
| bemitzvahready.com | 1 |  |
| beor-torah.com | 1 |  |
| knafaim.app | 1 | daily.knafaim.app |
| habaytacasalatina.co.il | 1 |  |
| hatanya.org.il | 1 |  |
| ic-torah.com | 1 |  |
| ishama.fr | 1 |  |
| itim-latora.org | 1 |  |
| itorah.life | 1 |  |
| jashmal.org | 1 |  |
| jewish360.org | 1 |  |
| keviut.net | 1 |  |
| kitzuryomi.app | 1 |  |
| ktavlesefer.com | 1 |  |
| lev-israel.co.il | 1 |  |
| machontbm.com | 1 |  |
| mechon-mamre.org | 1 |  |
| mikrael.co.il | 1 |  |
| mitzvahli.com | 1 |  |
| nerlazadik.co.il | 1 |  |
| netivothashas.org.il | 1 |  |
| nowminyan.app | 1 |  |
| parasha.app | 1 |  |
| amitis.co.il | 1 | rambam.amitis.co.il |
| ravhirsch.at | 1 |  |
| revisetaparacha.fr | 1 |  |
| poteyahetyadeha.com | 1 | sephardic.poteyahetyadeha.com |
| shnayim.org | 1 |  |
| shtender.com | 1 |  |
| siddur.com | 1 |  |
| sinun770.org | 1 |  |
| madraigos.org | 1 | steps-for-success.madraigos.org |
| studysacred.com | 1 |  |
| guemara.com | 1 | test.guemara.com |
| theachdusapp.com | 1 |  |
| orayta.org | 1 | tools.orayta.org |
| toraglobalai.com.br | 1 |  |
| torahlight.online | 1 |  |
| torahml.com | 1 |  |
| tref.app | 1 |  |
| tzadok.ai | 1 |  |
| 929.org.il | 1 |  |
| artscroll.com | 1 |  |
| ateretmenashe.org | 1 |  |
| brityeud.org | 1 |  |
| drashx.com | 1 |  |
| ein-aya.co.il | 1 |  |
| kohanimyeshiva.com | 1 |  |
| kolhalashon.com | 1 |  |
| lahak.org | 1 |  |
| safahat.org | 1 |  |
| tiktorah.org | 1 |  |
| zohar.com | 1 |  |
| yeshiva101.com | 1 |  |
| yombeyomo.com | 1 |  |
| yomicentral.com | 1 |  |
| zugot.co | 1 |  |

## Academic, libraries and institutions (16)

| Domain | Sampled requests | Hostnames seen |
|---|---|---|
| hebrew-academy.org.il | 37 |  |
| daat.ac.il | 37 |  |
| archive.org | 31 |  |
| yctorah.org | 22 | learn.yctorah.org |
| huc.edu | 8 | cal.huc.edu |
| openu.ac.il | 3 | tablet-otzar-org.elib.openu.ac.il |
| jewishbooks.org.il | 3 | wiki.jewishbooks.org.il |
| gutenberg.org | 3 |  |
| openathens.net | 2 | tablet-otzar-org.eu1.proxy.openathens.net |
| lieberman-institute.com | 2 |  |
| dicta.org.il | 1 | library.dicta.org.il |
| haifa.ac.il | 1 | mw27.haifa.ac.il |
| nli.org.il | 1 | new-bookreader.nli.org.il |
| uchicago.edu | 1 | penelope.uchicago.edu |
| colby.edu | 1 | web.colby.edu |
| tufts.edu | 1 | perseus.tufts.edu |

## Christian, Bible and other-faith sites (37)

| Domain | Sampled requests | Hostnames seen |
|---|---|---|
| bible-reader.com | 136 |  |
| theothermatthewmiller.com | 96 |  |
| bskorea.or.kr | 78 |  |
| explainingfaith.com | 75 | compass.explainingfaith.com |
| israelglory.com | 57 |  |
| caminoaisrael.org | 56 |  |
| alephandalpha.com | 40 |  |
| thetanajhub.com | 32 |  |
| sionplataforma.com | 32 |  |
| jewishbible.org | 21 |  |
| losdelcamino.net | 16 |  |
| bibliavilaga.hu | 10 |  |
| biblegateway.com | 9 |  |
| verbum.com | 8 | app.verbum.com |
| cloud.church | 8 |  |
| sunnah.com | 8 |  |
| csbible.com | 7 | read.csbible.com |
| manadeldia.com | 6 |  |
| redimidosdelasnaciones.com | 6 |  |
| szentiras.hu | 6 |  |
| ebible.org | 3 |  |
| biblehub.com | 2 |  |
| biblia.app | 2 |  |
| ffoz.org | 2 |  |
| israelobserver.org | 2 |  |
| quran.com | 2 |  |
| newadvent.org | 2 |  |
| turath.io | 1 | app.turath.io |
| bible-api.com | 1 |  |
| ccel.org | 1 |  |
| faithlife.com | 1 |  |
| j-bibles.com | 1 |  |
| mabible.ch | 1 |  |
| spiritofshabbat.org | 1 |  |
| vozdafe.com.br | 1 |  |
| evneetacademy.com.br | 1 |  |
| jepd.org | 1 |  |

## Personal, dev or unclear-purpose sites (46)

| Domain | Sampled requests | Hostnames seen |
|---|---|---|
| shirafischer.com | 69 |  |
| dovid.me | 61 | g.dovid.me |
| ndvbt.com | 49 | ben-tovim.ndvbt.com |
| jeremygaisin.com | 28 |  |
| grahame.dev | 18 |  |
| huggingface.co | 8 |  |
| buzzoai.com | 5 |  |
| orifogler.com | 5 |  |
| btbmn.com | 5 | rambam.btbmn.com |
| aptphila.com | 4 | intro.aptphila.com |
| tav22.co.za | 4 |  |
| adi-amsterdam.com | 3 |  |
| chotmcr.info | 3 |  |
| zevb.dev | 3 | hayombn.zevb.dev |
| jewishzodiac.com | 3 |  |
| noahlg.com | 3 |  |
| barqx.me | 3 | qcl.barqx.me |
| ebi.ac.uk | 3 |  |
| bl19nord.fr | 2 |  |
| dishcuss.com | 2 |  |
| englishtime.co.il | 2 |  |
| meir.pro | 2 | hayom.meir.pro |
| aztodev.com | 2 | mishnayot.aztodev.com |
| quantifiedcantillation.nl | 2 |  |
| maison-sassi.com | 2 | torah-progress.maison-sassi.com |
| yaakovbeckerman.com | 2 | torah-research.yaakovbeckerman.com |
| davidmunozart.com | 2 |  |
| oranburg.law | 2 | chumash.oranburg.law, havruta.oranburg.law |
| it-plus.site | 1 | asfar.it-plus.site |
| avivwaiz.com | 1 |  |
| linguavision.net | 1 | daf.linguavision.net |
| israelspot.com | 1 |  |
| slaks.net | 1 | leining-tables.slaks.net |
| hania360.com | 1 | limud.hania360.com |
| naiappsil.com | 1 | onot.naiappsil.com |
| rakmila.com | 1 |  |
| shmuky.dev | 1 | sk.shmuky.dev |
| zweig.cc | 1 | tehilim.zweig.cc |
| girsology.com | 1 |  |
| holidaycalendar.io | 1 |  |
| kkl.org.il | 1 |  |
| lipsker.com | 1 |  |
| lovingkindness.co | 1 |  |
| rabbisimulator.com | 1 |  |
| thechutzpahchronicles.com | 1 |  |
| typescriptlang.org | 1 |  |

## Indie apps on hosting platforms (top 75 of 335)

These are mostly single-developer projects, many AI-built (Lovable, base44, chatGPT sites, Grok). They're real users of the API, but they don't have a domain of their own.

| Host | Sampled requests |
|---|---|
| daf-yomi-hoshea.web.app | 455 |
| zohar-diario.lovable.app | 309 |
| shtut.pages.dev | 287 |
| gemara-wisdom-spark.lovable.app | 259 |
| akivagutnicki-crypto.github.io | 250 |
| vocal-pudding-a8f13e.netlify.app | 145 |
| harambam.pages.dev | 136 |
| chitas.vercel.app | 121 |
| rambam3.pages.dev | 115 |
| parashah-day-by-day.lovable.app | 112 |
| limud-parsha.sites.tab.bot | 100 |
| talmud.lovable.app | 83 |
| daf.tiiny.site | 79 |
| nachyomi.netlify.app | 64 |
| mobilecal.pages.dev | 60 |
| breslevlife.sites.tab.bot | 59 |
| jew-luach.pages.dev | 40 |
| otzar-shalhevet.vercel.app | 36 |
| sifriyat-torah.netlify.app | 36 |
| trh.lstrashnoy.workers.dev | 35 |
| mesoreshateitsh.vercel.app | 34 |
| tefilati.pages.dev | 34 |
| 70panimlatorah.expo.app | 33 |
| yosef-memory-forever.base44.app | 33 |
| baalhatanyaapp.vercel.app | 32 |
| studychumash.web.app | 31 |
| holech.workpages.workers.dev | 30 |
| tashema-ai.vercel.app | 29 |
| asam26.github.io | 28 |
| limud.albertterzi1.workers.dev | 28 |
| shmuli9.github.io | 28 |
| tinyvel.github.io | 28 |
| nisim-memory.base44.app | 27 |
| dafsearch.netlify.app | 25 |
| svivat-limud-torah.web.app | 25 |
| garrywayland.github.io | 24 |
| gematria-app-version55.grok.me | 24 |
| limoud-yomi.vercel.app | 24 |
| lamed.leivib.workers.dev | 22 |
| limud-yomi-5x9.pages.dev | 21 |
| noam2058.github.io | 21 |
| pinkas-chidushim.web.app | 21 |
| havruta-rho.vercel.app | 19 |
| hatanakh-hayomi.vercel.app | 18 |
| imitzvah.vercel.app | 17 |
| mikra-rashi.ai.studio | 17 |
| shtetele-app.github.io | 17 |
| torah12.yayou1948.workers.dev | 17 |
| gemara-app.web.app | 16 |
| limud-yomi.pages.dev | 16 |
| limuda.vercel.app | 16 |
| rashi-roots-map.lovable.app | 16 |
| yom-beyomo.netlify.app | 16 |
| sangcorp.neocities.org | 15 |
| shmorgy-cmd.github.io | 14 |
| torahday.netlify.app | 14 |
| bepicha-ubilvavcha.web.app | 13 |
| eliezerba.github.io | 13 |
| honey-dream-falcon-zippy.grok.me | 12 |
| meshorer.base44.app | 12 |
| mishna-neshama-16lw.vercel.app | 12 |
| orayta-eight.vercel.app | 12 |
| oraytadeorchay.pages.dev | 12 |
| scripture-study.eliyakimshmuel.chatgpt.site | 12 |
| shteigen-yomi.pages.dev | 12 |
| shtetl-chaverim.sites.tab.bot | 12 |
| juicy-daily-mishnah-path.base44.app | 11 |
| mishnayot-sheli-learn.base44.app | 11 |
| parasha.mish.site | 11 |
| sources-footnotes.vercel.app | 11 |
| tfeeling.netlify.app | 11 |
| heb-text-strip-and-scroll-size-length.netlify.app | 10 |
| innocent-mishnah-soul-link.base44.app | 10 |
| shmuelw.github.io | 10 |
| yaffe-lectures.mendelyaf.workers.dev | 10 |

…plus about 260 more, each with fewer than 10 sampled requests.


## Server-side callers (no referrer), by user agent, last 7 days

These send no referrer and every one arrives from an internal `10.8.x` IP, so they can't be counted as distinct clients. Named integrations:

- **Named apps:** WordPress plugins (1,623), Jewish Time (1,149), PortalHadafHayomi (259), AllDaf (104), Shnayim (102), ArtScroll (73), DailyQuotesWidgetExtension (170), Electron apps (211), our own Sefaria mobile app (1,356)
- **Generic HTTP clients:** Python-urllib (35,748), curl (20,921), Python Requests (4,900), axios (1,349), okhttp (2,010), PowerShell (696)
- **Crawlers and AI agents:** CorpusCrawler (6,179), Cursor-GrokBot (1,119), AhrefsBot, PerplexityBot, Amazonbot, Applebot, Googlebot, bingbot, FacebookBot, ExaSearchBot
- **Unidentified:** "Other" (119,435) and no user agent at all (11,282)
