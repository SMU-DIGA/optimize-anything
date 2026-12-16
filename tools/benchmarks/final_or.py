"""Full OR-Library knapsack, assignment, warehouse and set-covering catalogs.

The official *info.html pages describe the formats. Inputs are anonymous
minimization MPS files, preserving the conversion used in v43–55. Only
the manifest, conversion and source digests belong in Git.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import io
import re
import subprocess

from . import external43 as base, external53 as extra
from .peers import ROOT, digest, require

CACHE = ROOT/'artifacts/benchmarks/final/or'
INDEX = ROOT/'docs/benchmarks/final/or.csv'
FIELDS = ('family','suite','name','format','sense','reference_kind','reference','sha256','bytes','source')
COUNTS = {'or-mknapcb':270,'or-mknap1':7,'or-mknap2':48,'or-gap':60,'or-gap-min':24,
          'or-cap':49,'or-scp':80,'or-rail':7}
RAIL = {507:63009,516:47311,582:55515,2536:1081841,2586:920683,4284:1092610,4872:968672}
SOURCES = {
    'or-mknapcb': [f'mknapcb{i}' for i in range(1,10)],
    'or-mknap1': ['mknap1'],
    'or-mknap2': ['mknap2'],
    'or-gap': [f'gap{i}' for i in range(1,13)],
    'or-gap-min': ['gap'+k for k in 'abcd'],
    'or-cap': ([f'cap{i}{j}' for i in range(4,14) for j in range(1, 2 if i==5 else 5)]
               + ['cap'+k for k in 'abc']),
    'or-scp': ([f'scp{k}{i}' for k in ['4','5','6',*'abcde','nre','nrf','nrg','nrh']
                for i in range(1,11 if k in ('4','5') else 6)]
               + [f'scpcyc{i:02d}' for i in range(6,12)] + [f'scpclr{i}' for i in range(10,14)]),
    'or-rail': ['rail'+str(m) for m in RAIL],
}
AUX = {'or-mknapcb':'mkcbres', 'or-gap':'gapinfo', 'or-cap':'capopt'}
INDEX_SHA256 = '21b53522ee68c6818a52d98bb6bc1aa58c8652f678ca7906f0f93af353c32cf1'
PINS = {
    'cap101': '7f1d0e32808b8c1bd9e3f49ee42dd758abb5a157da63ed52182f22bd14919ebe',
    'cap102': '52725adf3d065fa7e6f365817c9ba5d9cec1261f93403b30fd15e00dd2cb8b40',
    'cap103': 'c22544480223e067fad39960171796d681e44b5e20041c4280779b9d57b65198',
    'cap104': 'cc4c0ab975191650dc12d85d7c93b6cc649ec5a448a29218fa39953451e16833',
    'cap111': '16b09017bb73164a5490fe9cd71a36da9269c702e8559b542e23a84d4e25774a',
    'cap112': '1c21ffe08e88c58266be120df42a62a7be00e68f00bce88fbe304a879d7681df',
    'cap113': '8f38e1288562cd1334f2f4ea4d50720b5212a64aee2503c1a5a8046d27a31fc0',
    'cap114': 'da4e7d25b11594e1621406e3a1ec8d2dce402d14f576ccaa88b42409afee221b',
    'cap121': '9fae6b8dc3ec29b75632615fda44ae97454f5bc2fb764b1a32cad86c80e78ff9',
    'cap122': 'f9ea702cec5d5d15135f897357ce660bb7e6d59c46ca83d6de7fc66c25f889a3',
    'cap123': '15fd1730362c020811f7b27001af4280750f1e358238d619755cfc8c9171a76c',
    'cap124': '5b7bd219ba1ba9ead7f50e6fe2d88958eccd56c648de8b8da6fd968f4efa22d3',
    'cap131': '3ea70c64d029f21a2065b588c4ffa7b0d60cab6ee82fd7775360e0f7e007b36a',
    'cap132': 'f9826bdee15ab1b0594170a9fafbcee7911e8dcf61e441886883fab77a4c1886',
    'cap133': 'c200ca2e51cd58b3b3fc5a43c584aa3c4c5b6ddee91fd90983c998ebdb90f402',
    'cap134': '664737506cac1ac7c641e7daf618602e890a53d04cfde31389c98fff38112d7b',
    'cap41': '31fa9f6ad3c684c66392f0ad5dfa3dcd0262a404ea02a79238f9a1200071358e',
    'cap42': 'fa065519070061e3eb897b5b91e22e053cc6a15e76297906294a56d90cfba27e',
    'cap43': 'a19afbd39576615f9ecc69f1a4667c80ddb77878c09a656db9500e39763a8e46',
    'cap44': 'd0ee030dbdc08e3d5f57cfc3337c546d85635b4ea9e14507bab91590696c3279',
    'cap51': '519deaa93fa8000e73a5d0f06149ef157b5b6a96d2711690178693f2547735ea',
    'cap61': '25242994e36e377b16fb9f943bb201641ee03682e84842764db6ab66d931214c',
    'cap62': '73d2f244040e44068da5a8b4d2fbbe2fbdd7d672a73dd182439f2fcfbc8ff39f',
    'cap63': '6692ce849999847180ab50813cf6b7d2241fc4ab39d480da86b26845032ff1dc',
    'cap64': 'b2fa37305a456768560c5706cca36d84eaff86d16dc7bc9d1afb96d55fb4110d',
    'cap71': 'dda7a533a674bd5c82766f58aa3ccb995f9cf7f776210f9aa1a7a49406ded8dc',
    'cap72': 'fbbc19aef762f3db1d1ba79500fee3268b36e4d482d6062a81153787b58174e1',
    'cap73': '36ed79748e049e01fe7e2f254aeb62ef64ebef5090caf770083242089352c703',
    'cap74': 'a740928ead01307256663517055486660d8303b6c61b1a0b2b1e9f2b2fc3af06',
    'cap81': 'ebee3fd87144278f5559e80a87f1ab057147059f6b7f6b13e3691a2e73d03c70',
    'cap82': 'b135daae3b9ae598a93fac8b17f77050b903df05b0e3e5d7e516cc8a04bf4bf8',
    'cap83': '4a83e58e6c934103e0b6883a06f223a3181bc774e591760317f4c71cae3e0f93',
    'cap84': '09ffb7e2a6ef05c7be858a35762711c262175ba45acf22bbaa7d0cf38b42aeaf',
    'cap91': '720045eef844a6515670deebd5e6ab0462294a204ea90c51bc536572989f51f6',
    'cap92': '7f9b62ff74b550e1ab15f3801119c3bb824203a419efa02b399132c83ea3011d',
    'cap93': 'eb01cddb3746533bff4a85343a72247c84ead4f21575dc6e7569829f58efd771',
    'cap94': 'ed4e216a14997e452f701f841b741efc573d3911ab492146cf7fb62f0e3443d4',
    'capa': '99df07aec953ac1e1d5e63578a0600aa3b899606a6a19fc1dfcf1a24739783f8',
    'capb': '1f35015e05b629877ae805f737c575e50ece0c71d4b818c7b63c0687f14f7728',
    'capc': '0c6e58103427b45c23829ab1a5b9fa92d01a3bfe0bac29085e3246ff23753011',
    'capopt': '62a1ebca1a102f3fe5a43ebef3262a5350534c7dcd4d0e60578cc5016f3193ca',
    'gap1': '3395ba9f775d5a608ad107e946021a89688bc0d62b5a5c07585744ea98b1d706',
    'gap10': 'cf61d6b2c94ae2e6c74ba2b6afb787672b03c52980d08755ce2aca513de0fcf5',
    'gap11': 'baa3d922c87daa41f57bbfb6d2f550cc052e19cacb248911d25719e470dd10fc',
    'gap12': '1d2194a19ba44a57ac13df745c181e4f7a7e665a426a9602336262803665fa8f',
    'gap2': '84ea4769a7a03e87746be10951fe64b32572c90be4c1c531ae92d437c2c8577b',
    'gap3': '1f3e510ed64f51d66ae937da92c47f129296de910134832ec68e3d088c0ca1b2',
    'gap4': '5dd459ffba5bd9230ca4564eed60a15e969b40425980fcd86d1179fe57a6c0a4',
    'gap5': 'ee5348cba2f894370273a16a8c157795f0e480f1f65fb645e36b6d1cb9e16eb5',
    'gap6': 'ee8a4a3cec50bde1b8544ba8d2908b0e00266b32630fa0ed2a04ef363656a784',
    'gap7': 'd2014b2f271bf06852e6f52f1063a93e16952ffd707e21383af1e77555d6c059',
    'gap8': '6accdf67435fd37dbe9443412a3adaa7cf23845791868f98e1c36725ca05e3cd',
    'gap9': '7f5f062592237ed267ba156d5f92c65b3913ade6b7e090b6ed9d98c606428294',
    'gapa': 'cc6b50abf72f2862bb8b3fdc928372102f12b3ab4a15da2ec9a0beabba2dad30',
    'gapb': '67f8374979cef7767109108a48fb0a60d310d15cde0fbdae38d543be17255f60',
    'gapc': 'a031252f57febef30067deeaf48a44ab3ab93ccc6e10bf95a775a8646025a0eb',
    'gapd': '4e9e843ff7766d65a0d0b370b2ca79d2b468709ba1e39f470553c3d13873d52b',
    'gapinfo': '6cc31c6d883942a062f8dda84e1d8833f52637796e5ea246d981cb8014430cb2',
    'mkcbres': 'b7965362550910ce93220f0522a0f5dbd7e6e3ea30640576ba1359a4ddfe9607',
    'mknap1': '727c5f90b6acafa0896ce4b5b5559e2995303b735ee083a07e9b724738fac283',
    'mknap2': '5acd4c5eee04273f56800f95cac7ea847a95b252db3df345826ee598e646faeb',
    'mknapcb1': '53011406c49617c8fe0bd783cf4bd3f0552657a70d56529c926304f750d995c3',
    'mknapcb2': '3a90938318e989d8706c5415df3716ea547806761a58bf282f899cfecf08ad90',
    'mknapcb3': '163821f9990e1e408b7a550dad0f22f4be9195843123227b5f82b2d71e29a0fd',
    'mknapcb4': '291183198f7842f52a40979283fac2f42e5cccbca500dada05d51fa36797a039',
    'mknapcb5': '2b415ee9234415c2fe79af0cd0c445bed143e48982a995a6a1c020bb17810dbf',
    'mknapcb6': 'ba56d75ecae68e94581b477bd36b925034c04ee6e4b03876a816de9031a3e321',
    'mknapcb7': '22442d9a0d32874c4fabb886ab8586e5b85bdf9d0a4d6624720d069b1591427d',
    'mknapcb8': '2cd2e805dc7e7e3a2aff41e9bf3e527ca68682c6d877bddc6618efae82d944d2',
    'mknapcb9': 'c834aef31173394b6d4b5651b0a1a2d0f0a597c27411203b367c51f26f11fe4a',
    'rail2536': 'c3b6b90ce43661902c351ad273dacb4df0a917e73c1d4415d1ccf3309dc1088e',
    'rail2586': '96dcae73e6019757fa6fd2c6df2af2319ef08adefde4aeea33e4d6ba027c942c',
    'rail4284': 'c554cf604ce00426401b1d47e087498b22c5904c9f8f796cdd4d4f228a9bf5e6',
    'rail4872': 'f381563136b5b911fb112448634ed182a8a56e9975d1461744111775e62d3f6b',
    'rail507': '1ea75c0f207cba68d2e7f5e369058107826c7473fb19b5b89c26ce3d03bbd19c',
    'rail516': '7938c9c6ae9feb6f772dcc604673cbeb70c60436cb29b9736571ab2cef85c051',
    'rail582': '630c5e027ae0b392bc802aed012f6b83d2f8311c308880799f10a230f107c67e',
    'scp41': '85788fe18b2af8034fea25619a8ce0e8db1c870935854f73d9be4bb721ae445e',
    'scp410': 'd10d8531380a005299a4dce4c08a77c11568cdbd484a0ccf1da3a3e7c65b5187',
    'scp42': '08094a5dda03cdc4975e5750978131f45462645ff1f44abd0816c05cf706edd7',
    'scp43': '19e94d9825584b00fb795af2bd3cd17d1e21966ad75c563c8b936da8b83c4105',
    'scp44': '253cc2e40df68757edb97b272d4b844000297b40894532bd85e33e2e045a6c68',
    'scp45': '05ddb202c92a26623036486fadd089f73d5ec0ce8cfc262ca44f17a3b9de8863',
    'scp46': '465c0a82beed8789cf0ae6104c035925d4539b6967956428cd8fbafe65a1c316',
    'scp47': '74bcc2f3544a37c4ef0f18cce72285a665137e9b509fb48e8ab1be581c10a9db',
    'scp48': '5c1137889bc04ea982f21ce9783c16fb88092d628fd9fe739150821cc03f3be8',
    'scp49': '4239aa79093ee7cb00ec2958ad5f6e092b0f099742cbd2822bd8ad9177c18c79',
    'scp51': 'c97d8cb7b00e8528efb9114565c02292fd5efa147ce4bf8e6208df843d1a60f8',
    'scp510': 'e7d521e4d2df266cb80d87d9f43604bac0805d2bb634b959b21a2f934cb32e87',
    'scp52': '070585918b02d5eee078b03373b6cc4e6d5b1643da06e4b18a3f06963cd1f1b0',
    'scp53': '15bf4cdf3e88040b11f9991389c5285001fa665f8a22fc1b17f30a9616a8131a',
    'scp54': 'ff32fd1cb0eadd2f056a5eb7b08ba60934253ef2546b449159d5c379d7c803ab',
    'scp55': '939e60400a50bd9ca400e90242e5d9085fa7350a74c8827ecc328dfc74f84395',
    'scp56': '1cbb7f77759117fb18c15be5c6b1f79dbf85999ed1f98ba6710b5db82d8e04c9',
    'scp57': 'f953675a5252b8108cf438307eefc95edab69ff057bbc4fc601e02b9ff60e51f',
    'scp58': '23868d4492a4dc1d8879d20fff14aecfe0bbe9181515395a4ad175f69502fbaa',
    'scp59': 'cc8bf6b4f4f56ac076041e2f28578e25438bb6de19d32c57432f28de2d255d96',
    'scp61': '1c3ac390aded677808d035c79f67b4e53f267b4834d534945d4ab80f8ac3d31b',
    'scp62': 'd496833a8234fb5fd2b091f87d72e40bba573b4bd3c2dc321930f2a0b8604500',
    'scp63': '312a97df057b8a9059dbd8c057b41a1506af2a809dd14daafeae61c984062fa6',
    'scp64': '8503f1cc32c8641b0ece857518131b973bf79708a41efcd4d3368a2c5d93921c',
    'scp65': 'cd7deeaf475aacc8997c10337a2a7005d7e5c4eb3d9d6b6a71daf9799c6c2eca',
    'scpa1': 'e47f63dcaf249b141396a0ad9dbb34ace7b97de3d5554907e0bbf5389a5bf39d',
    'scpa2': 'e8fd17b3e0e505c905531d561f4f594a592d23963fb4bff4115fcf0e58b307de',
    'scpa3': 'f94819f246404fec3e84ea05c04dacca271a1c8f93cfb2dc398dd693d9eda7a9',
    'scpa4': 'bee46166d53b16141d0148cbe25b16da358bb0de8b7b2ae935c70a302cd481d3',
    'scpa5': '676c40fc9a984507922345cefb59a6b1f5ff42256e8913e4d470d151eb625255',
    'scpb1': '301b3235b29af5e20f4f4478d5e0f8a472ade9139495fb74d8a9c70811c91fc1',
    'scpb2': 'd89600b2f4c6300199063aa84346e537819e2ff7837873e911ba2fdeefd059ff',
    'scpb3': 'fb76451bf349d1ecdbcfad1dbf12902e901a306b5caa9be78095ea7860cb0924',
    'scpb4': '2af8da888923351f192fc7b604e8b3aca58fdb7b65dfa9660a824669742b6e22',
    'scpb5': 'ba760cb95a5294a4b64f8fbddb67f4030833f89817c869d64d94208d4b1a72cf',
    'scpc1': '2edb7c60a7b237184d2d1bd2e0548626e7cb68274fb5ed8729ff3c96274f30b4',
    'scpc2': 'e5eee8ff791b3cef6d798d22de4adef0c29ace58c956557c9ac57e2366f04b4c',
    'scpc3': 'ee57a67bdedf79cd8fd4db862d5c24534a29ce485b11a67d18e07107bdf2e515',
    'scpc4': '50f6664962ab5310c0f69cd1c7279da4a8df6ababe6b1ff8af6817e44d606b6c',
    'scpc5': '964524c45719d928d9f8f78da721e118c8cd5ca3e8406b25e74e7499bb9911ac',
    'scpclr10': '7ae9fa82a59ca6d411cf179ef3541183c4c18c03bac0a18fb81814536563a441',
    'scpclr11': '4de5c8fa47124988b35839eeaee3b67a6f28b24159a3db854826e29298673847',
    'scpclr12': '10f228f4419bdc4b2a698289b58509606a92c222ec2612234970e39e02fa528d',
    'scpclr13': 'd46def0ee4e3d8e161051d5122ef597bfb855de48b4ead3d07c89d186b9b9402',
    'scpcyc06': 'd92472193b3eb69ce675941da0a4a6a4c5a7d31f6d2b4e1ff7815d4d298011d5',
    'scpcyc07': '0b358ecba9227bb2e942f9b4edf9a6c557483df6157b5aa2b73e4e4882f020e3',
    'scpcyc08': '89a8a298d01cb8a87597cc15b7498ed2e0066ca0a8bdb87a37f897488adda504',
    'scpcyc09': '7a1e374bcf61ab77bf3913738f0fcd01a4cf0d13912a3a6005bc9db85fc774b0',
    'scpcyc10': '0f53dc9cd09c16ee3e11e01313be0ea209b81832658770a1f2d35e267b5d46e7',
    'scpcyc11': '77f9b41b62caa047b1d99dac1cb87f77c11ac0acd8bafb59a45fc0fe65ee80d4',
    'scpd1': 'df385a06892e9c72f70555a08187407d38322a7b2a4a0ef8c7f8c5b0cf72a9f5',
    'scpd2': 'd7f1f02605500b679842e5c83d90dd30caee92fa4384bee4940d9719c63e6be2',
    'scpd3': 'e22e632b7392bf13dc7cf322130a7ab1239b0bcbfda511856d81fb73ecd99ee4',
    'scpd4': '735a292f127584092bdb62941e042f44cbf7c93d8d9c7468d6a97c9d5548ccb0',
    'scpd5': '52aa055bd3ef900a451a7c665e72677dc989010e12287edca1ee4bf9550fa1b7',
    'scpe1': 'c04388428fd4050661d9a14e2beb50bc3fc203856a0cab2a782c3ea751da6246',
    'scpe2': '4f8cc3b46794583980f3ba8a0d1ba4ec8a7ce8e0e08553caa4c49f7221d41c8c',
    'scpe3': 'b314906d85d852a2dbff9b6b536b44720c22b7d0fc7039d37a722ed3f5ba700b',
    'scpe4': 'dddeb72f933467237223f2fbd35abca659f1fe22bf4abfbd36d649ce16d4e236',
    'scpe5': 'c45d19716391da9500acbc6f36ea76efbbc48407aee681723140538c95acdf38',
    'scpnre1': 'd47ed62600f686c0a37c61f51606c5eba42ff0201fcdd9cb824fbb4ed823e0df',
    'scpnre2': '305ffd74282d5280351465b0362f78c99a296fbd8ffee188461b48c8bdfc5b23',
    'scpnre3': '53237a6e9e7210edc5a5123c568cbd047234121d49850a9b7756dfd529fad821',
    'scpnre4': '337726599934cda5d44d5c2df965a3a9958f3e6da5e4b6ab82f7134b1dc0f1d9',
    'scpnre5': '8ab78be03043f8ac1934dc0e82ae9b70ef21038799f597a5047ebd32f9fca666',
    'scpnrf1': '85685258dee69f21aedd8cf6246ebf51a8e7e93e40e61d71fc2beaed54362370',
    'scpnrf2': '6b60e0d6fae1ed81a9b1c6c6e6bf616cea4846668df12fb1f512b065040fdb98',
    'scpnrf3': '63ee594cfe45332cd30481e27772c548559a25feec2995e2e56b04ebce3f47d6',
    'scpnrf4': '00763b8683d0880f5c05d67825418c4b7631a712a8641bb7a473ab46192b89c9',
    'scpnrf5': 'fa44b2c468f1291745952cb86f4a3c4062ee8536502ff30949aa9f55ca526665',
    'scpnrg1': 'ca3b01d305d33db1cd01b4cb8e8d2718e2d5773387afc6dd1a4cdb1945722dd4',
    'scpnrg2': '11cf31e6a1b850d0efca5873f10072335c52404acca62c9c83a5aaf396521b54',
    'scpnrg3': 'bb408dc057bb2bc04bcc6334acb440b8014c459d186b6dc6342bcebc0bd13e29',
    'scpnrg4': '07597c9bd064cb0210807104d59a2ddc7d7f7a5ee39ecdd113931fed6649777d',
    'scpnrg5': 'd2ac940bef937984a5d1b720fdd9a8dc3478dcfad73fa58a6bc44fb11d980400',
    'scpnrh1': '7bc0e64eb601ba6327b356dafb041206d0f7c84f7867d97a6bdb07d3998f95c2',
    'scpnrh2': '77b710c07e045d39ea9ebb5739adecb2476c85b6d0ebcb6209a310eb999a210c',
    'scpnrh3': '7adad74e197e807f0c0fb72ccfbc804f7fb9756c2a8e19baf2e9938c16805d89',
    'scpnrh4': 'ada7e3e4b547626623e7bc0c990abac5ca8296b469fdbb26ceafd2e4beb49fda',
    'scpnrh5': '827afb4d69ce6acfcb379f1b0f3a380b04c9bb99f44e2d436d4ed8535cb89b8c',
}


def _url(key):
    if key == 'gapinfo':
        return base.URL+'gapinfo.html'
    return base.URL+'files/'+key+('.gz' if key.startswith('rail') else '.txt')


def _source(key, download=False):
    url = _url(key)
    path = CACHE/'source'/url.split('/')[-1]
    if download and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = subprocess.check_output(['curl','-fsSL','--proto','=https','--retry','2',
                                       '--max-time','90','--max-filesize','30000000',url])
        require(digest(raw) == PINS[key], 'Updated OR-Library file '+key)
        with path.open('xb') as f:
            f.write(raw)
    raw = path.read_bytes()
    require(digest(raw) == PINS[key], 'Changed local OR-Library source '+key)
    return raw


def _metadata(suite, name, key, kind, reference, raw):
    return dict(family='mip',suite=suite,name=name,format='mps',sense='min',
                reference_kind=kind,reference=str(reference),sha256=digest(raw),
                bytes=str(len(raw)),source=_url(key)), raw


def _classic(text):
    # The example in the preamble is not a 49th test. mknap2 lists
    # capacities BEFORE the coefficient matrix, unlike mknap1 and mknapcb.
    blocks = re.split(r'(?m)^\s*problem (\w+)\.DAT\s*\+{29}\s*$',text)[1:]
    require(len(blocks) == 96 and len(set(blocks[::2])) == 48, 'Bad mknap2 headers')
    for name, block in zip(blocks[::2],blocks[1::2],strict=True):
        values = list(map(int,block.strip().removesuffix('+'*29).split()))
        m,n = values[:2]
        require(len(values)==3+n+m+n*m and min(values)>=0, 'Bad mknap2 payload')
        profits, caps, matrix = values[2:2+n], values[2+n:2+n+m], values[2+n+m:-1]
        rows = [('L',[(j,c) for j,c in enumerate(matrix[i*n:(i+1)*n]) if c],cap)
                for i,cap in enumerate(caps)]
        yield 'mknap2-'+name, [-p for p in profits], n, rows, -values[-1]


def _knapsack(suite, key, text, refs):
    if suite == 'or-mknap2':
        for name,cost,n,rows,ref in _classic(text):
            yield _metadata(suite,name,key,'optimal',ref,base.write_mps(cost,n,rows))
        return
    for i,(cost,n,rows,ref) in enumerate(base.convert('mknap',text),1):
        kind = 'optimal'
        if suite == 'or-mknapcb':
            # Only the first table of mkcbres lists feasible profits.
            # Keys are zero-based within each (m,n) block.
            j = int(key[-1])-1
            require((len(rows),n)==((5,10,30)[j//3],(100,250,500)[j%3]) and ref==0
                    and all(abs(4*b-((i-1)//10+1)*sum(x for _,x in terms))<=4
                            for _,terms,b in rows), 'Bad Chu–Beasley dimensions or capacities')
            kind,ref = 'feasible', -int(refs[f'{len(rows)}.{n}-{i-1:02d}'])
        require(ref < 0 and len(cost)==n, 'Invalid knapsack reference')
        yield _metadata(suite,f'{key}-{i}',key,kind,ref,base.write_mps(cost,n,rows))


def _references(suite):
    if suite not in AUX:
        return {}
    text = _source(AUX[suite]).decode('ascii')
    if suite == 'or-mknapcb':
        table = text.split('Best Feasible Solution Value')[1].split('Problem Name')[0]
        refs = dict(row.split() for row in table.splitlines() if row.strip())
        require(len(refs)==270, 'Wrong mkcbres feasible table')
        return refs
    if suite == 'or-gap':
        # gapinfo lists three blocks of 5 rows, each row spanning four files.
        pairs = re.findall(r'\bc(\d+)-(\d)\s+(\d+)',text)
        require(len(pairs)==60, 'Wrong gapinfo table')
        refs = {}
        for i,key in enumerate(SOURCES[suite]):
            cells = pairs[20*(i//4)+i%4:20*(i//4+1):4]
            require([int(v[1]) for v in cells]==[1,2,3,4,5], 'Bad assignment numbering')
            refs[key] = [(v[0], int(v[2])) for v in cells]
        return refs
    refs = {}
    for line in text.splitlines()[1:]:
        if not line.strip():
            break
        tokens = line.split()
        if tokens[0].startswith('cap'):
            key = tokens.pop(0)
        capacity = tokens[-1].rstrip(')') if len(tokens)>1 else None
        require(re.fullmatch(r'\d+\.\d{3}',tokens[0]), 'Bad capopt reference')
        refs.setdefault(key,[]).append((capacity,tokens[0]))
    require(sum(map(len,refs.values()))==49, 'Bad capopt scenario count')
    return refs


# Nan Li, Tables 1.3–1.4. Keep the NRE–NRH group as feasible values
# since OR-Library distinguishes the 20 heuristic results from the 50 optima.
_COVER_VALUES = {
    '4':(429,512,516,494,512,560,430,492,641,514),
    '5':(253,302,226,242,211,213,293,288,279,265),
    '6':(138,146,145,131,161),
    'a':(253,252,232,234,236), 'b':(69,76,80,79,72), 'c':(227,219,243,219,215),
    'd':(60,66,72,62,61), 'e':(5,5,5,5,5),
    'nre':(29,30,27,28,28), 'nrf':(14,15,14,14,13),
    'nrg':(176,154,166,168,168), 'nrh':(63,63,59,58,55),
}
COVER_REFS = {f'scp{key}{i}':('feasible' if key.startswith('nr') else 'optimal',value)
              for key,values in _COVER_VALUES.items() for i,value in enumerate(values,1)}


def _rail(key, stream):
    """Transpose nothing. The railway source is already column-major.

    Build a single free-field MPS in memory. Materializing a list of 1M
    Python columns and a list of ~10M formatted lines would cost gigabytes.
    """
    m,n = map(int,stream.readline().split())
    require(key=='rail'+str(m) and n==RAIL[m], 'Unexpected railway dimensions')
    dest = io.BytesIO()
    dest.write(b'NAME INPUT FREE\nROWS\n N COST\n')
    for i in range(m):
        dest.write(b' G R%d\n'%i)
    dest.write(b'COLUMNS\n')
    terms = {str(i+1).encode():b' R%d 1\n'%i for i in range(m)}
    for j in range(n):
        cost,k,*rows = stream.readline().split()
        require(cost in (b'1',b'2') and 0 < int(k)==len(rows)==len(set(rows)) <= 12,
                'Bad railway column')
        name = b' X%d'%j
        dest.write(name+b' COST '+cost+b'\n')
        for i in rows:
            require(i in terms, 'Bad railway row index')
            dest.write(name+terms[i])
    require(not stream.read(1024).strip() and not stream.read(1), 'Extra railway input')
    dest.write(b'RHS\n')
    for i in range(m):
        dest.write(b' B R%d 1\n'%i)
    dest.write(b'BOUNDS\n')
    for j in range(n):
        dest.write(b' BV B X%d\n'%j)
    dest.write(b'ENDATA\n')
    return dest.getvalue()


def _convert(suite,key,refs):
    source = _source(key)
    if suite == 'or-rail':
        with gzip.GzipFile(fileobj=io.BytesIO(source)) as stream:
            raw = _rail(key,stream)
        yield _metadata(suite,key,key,'unknown','',raw)
        return
    text = source.decode('ascii')
    if suite.startswith('or-mknap'):
        yield from _knapsack(suite,key,text,refs)
    elif suite.startswith('or-gap'):
        maximum = suite=='or-gap'
        values = [v for _,v in refs[key]] if maximum else [0]*6
        for i,(cost,n,rows,ref) in enumerate(base.convert('gap',text,values),1):
            if maximum:
                m = sum(r[0]=='L' for r in rows)
                require(str(m)+str(n//m)==refs[key][i-1][0], 'Misaligned GAP reference')
            else:
                # The earlier GAP adapter negates profits for the first
                # twelve files. A–D are minimization with positive costs.
                cost,ref = [-v for v in cost],''
            kind = 'optimal' if maximum else 'unknown'
            yield _metadata(suite,f'{key}-{i}',key,kind,ref,base.write_mps(cost,n,rows))
    elif suite=='or-cap':
        for capacity,ref in refs[key]:
            name = key
            data = text
            if capacity:
                require(text.split().count('capacity')==int(text.split()[0]), 'Missing capacity')
                name += '-'+capacity
                data = text.replace('capacity',capacity)
            (cost,n,rows,_), = base.convert('cap',data,[ref])
            yield _metadata(suite,name,key,'rounded_optimum',ref,base.write_mps(cost,n,rows))
    else:
        require(suite=='or-scp', 'Unrecognized OR-Library suite')
        cost,n,rows = extra.covering(text)
        kind,ref = COVER_REFS.get(key,('unknown',''))
        yield _metadata(suite,key,key,kind,ref,base.write_mps(cost,n,rows))


def _generate(suites, download):
    if download:
        names = [key for suite in suites for key in SOURCES[suite]]
        names.extend(AUX[s] for s in suites if s in AUX)
        with ThreadPoolExecutor(4) as pool:
            for _ in pool.map(_download,names):
                pass
    for suite in suites:
        refs = _references(suite)
        for key in SOURCES[suite]:
            yield from _convert(suite,key,refs)


def _download(key):
    _source(key,download=True)


def catalog():
    raw = INDEX.read_bytes()
    require(digest(raw)==INDEX_SHA256, 'OR-Library final manifest changed')
    table = csv.DictReader(io.StringIO(raw.decode('utf-8')))
    rows = list(table)
    require(set(PINS)==set(AUX.values()).union(*SOURCES.values()) and
            {r['source'] for r in rows}=={_url(k) for keys in SOURCES.values() for k in keys},
            'Incomplete OR-Library sources')
    require(tuple(table.fieldnames)==FIELDS and Counter(r['suite'] for r in rows)==COUNTS
            and len({(r['suite'],r['name']) for r in rows})==len(rows),
            'Missing or duplicate OR-Library final tasks')
    return rows


def iter_models(download=False, *, suites=None):
    """Generate, verify and yield one complete, anonymous MPS at a time."""
    selected = set(COUNTS) if suites is None else set(suites)
    require(selected and selected <= COUNTS.keys(), 'Invalid OR-Library suite selection')
    ordered = [s for s in COUNTS if s in selected]
    expected = (r for r in catalog() if r['suite'] in selected)
    for row,(actual,raw) in zip(expected,_generate(ordered,download),strict=True):
        require(actual==row, 'MPS conversion or reference changed for '+row['name'])
        yield row,raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check',action='store_true',help='verify the pinned manifest without the source cache')
    mode.add_argument('--download',action='store_true',help='fetch missing official files and verify all models')
    mode.add_argument('--verify',action='store_true',help='rebuild every model from the local source files')
    mode.add_argument('--crosscheck',action='store_true',help='compare all knapsack MPS files with HiGHS')
    args = parser.parse_args()
    if args.check:
        print('Verified',len(catalog()),'OR-Library manifest entries.')
        return
    if args.crosscheck:
        import sys
        sys.path.insert(0,str(ROOT/'tools/rsi'))
        from milp.crosscheck import check_model
        for _,raw in iter_models(suites=['or-mknapcb','or-mknap1','or-mknap2']):
            check_model(raw)
        print('Cross-checked 325 knapsack models with HiGHS.')
        return
    print('Verified',sum(1 for _ in iter_models(args.download)),'OR-Library models.')


if __name__ == '__main__':
    main()
