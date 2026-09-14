"""Frozen SQL payload for the original Brain v1 Alembic baseline.

This payload was rendered from the pre-CU-384 schema and RLS builders at
revision 33f8fb31. Historic migrations must never import live DDL or policy
builders: later schema changes belong to their own Alembic revisions.
"""

from __future__ import annotations

import base64
import hashlib
import json
import zlib
from collections.abc import Sequence
from typing import Final

_PAYLOAD_SHA256: Final = "64b58296aa20f3971de2901555a862f73da388e2a9653e00d0b1727170fef23b"
_DDL_SHA256: Final = "e6c5bc616a4011b49b8c2781de0d3f5f500e4280dfaa6bd7c0755fbfd94ef599"
# The original DDL payload declares vector(768).  Keep its required deployment
# setting adjacent to that frozen payload so the historic migration never has
# to import a mutable current-schema catalog merely to validate configuration.
BASELINE_VECTOR_DIMENSION: Final = 768
_PAYLOAD_B85: Final = (
    b"c-rlKZFk%@lJ58Y6+Ah<N9x_SH_pstbM0i#X-l-N8AbB#ZpGu9<nmB#s>O&+wn?@u?VQ=)e(^>U01Iy<?Z|QaL((D(1)%t#s(>m0"
    b"|NJVxtKzIo^6aZ;-p^kh&HdTZ_xyh>{j<f%`I&d}(mOj}q6a67<-)s-qbe_+e>L??lxbDOu?^vN9ToT6Du4dfuZXyeuH#Ken(|BL"
    b"v44!ia`xiXmr6%*nwH*SON;*{D^K{hM0I;_<|jYS=I^|}`|qYAIqH9yRY6mVkmEYeE>2G++FcnJ0mq-xcIj}tf}11*d3r~${iDBo"
    b"hb_^`ncN5b?;yI~Wj6=YgDB6Ucw3=gS7C(zw=LqUxQNkH`t~YWqaUk0+HK+t5dggEmtlpzH6lholj<J*D0iDpSll0oWhN8EM0`}{"
    b"yCRB%>V6xGeXsk|t(7lwvY^E0bMG*XvvqZS$i1F;FZ|_O-#_!7db6`*@98(+O{5l0!R8=I=syLc<3V8{E#lh*j|g1m;^O33OB&_H"
    b"D!7U7)m)LB(-=S`1e-iVXsjeU7>Z?8?4l}Ig;hxY{@ddG>_v;QWB=vs;&ka9{PSN2&z}8O=GkTaoyZ?V>iN|n$7bUF;2q?bzo9{X"
    b"AWIwd@B`{;8B|DNNId}i5L}1lwXqLTzKw%zSY6Y<PnUDwhuM~KSVY$W)j*i-;wS%TiNN&AKlA5EKOB3r)3>vC3vagY4y!z<N=kcp"
    b"P$rvgibhJ^w8_L<ppyQvs*kLaK2;o@&rbctk$)%%Z0a2xOjOmzo6C5$O0qTkn^t=GU*CQ=QA+qKS>e%7|2{syz?$*R+&?-Y8ny$1"
    b"ub=!ysuUyqGD(pNfD}{%9;zD;x+9za$6&>=#QF>=spK}Suuy6?=+}04nI_S}M8;QC#E5nkgbe)4lOO%Xa`xk!<^SzAE6YC|$_#ef"
    b"l_P_;{N#E28=I_-={Y$&_WuEyo}fi=uujT~Zxi|u)I41*PR?F=uTUxPu%#bRDYIBy-O1_>topDqZc}fRsvEEd*ID^N(_Q@9J8ZE{"
    b"M@kUoWs=1~zAc9co!13O?wMBX2#Z320ToLc!lr7eh+Mh3udR*5Uzz)~y!CwU!Yf(9oRXC#pT=>K_%zQg`843XgAgk)xi~xdKNnWK"
    b"g57%<|24<X_croo^4Wx0aut_Vur2ai%ojb|y@$u0tTFj<SW9~fI2_ZiXMtNj70fEne8@0rO~2J3;yeXYrACnw*EZlgr4(g@Dp3f6"
    b"d-(RXKleGW`-j?jCeEbbl3+iS*@K>Ak^5YC3RSE7#0nIurZ=qC4yFLV)_JPqJm1lJuh=KSlZwXmGrE7Y3s>PLN$)+~R7s>H?gcU`"
    b"Xe`pnj5xXJI2R3RcS^?9AyIMj75NRW{s#FFX}ntF8Q5i><7wLa5dG&CNg+r7{}5kx8^XFlrVDmXzT_Zxy=0wJr<SMetJMzL0si3K"
    b"b{FvqO+2vxN+jc5sb<`vB<!=i3h0}7g(_)&b}Gt0WC(E5OjAD#LSCQjkirlml%zShg}3;_t>QGMP1^2?HPoPJR}@%v@N+`tq_82%"
    b"cF6B3=))H$NP9wp5^4YXgZH(`DIUi&?#G3RO2efq4=Pl#h^Y*-9HQao^vc9c-?}prt#X}0(l0;A%O%8$!1`g*<%U-{It*KNrDDdu"
    b"g1qdZo~9V=Rc$ze6sf1(mbX@|P3ek_HhC(waLVbfeg>==LLEycj4k;e8Ea~b23kQI%?g@An}XmVum9N(_NN`yw~Y&eHmFTh<D4rN"
    b"jW)<LT?tm#swZuYoLSWBP^koGhZ|*D>r$fTiK4}803E%W<;5mUlmDjNkVAcyr0r+awHhvY8y8r>+LDNNwTrs;#pas>_D?UWfrhY%"
    b"%RIfs%5xQNE7ayJ+{8u?tW&BMi(9Exf<LLDu4XpmjJt5VO%qgIzN-*+V;kVfMTjt&c_eb&reVZ>)}UKi8F<wBU0Ma8AEErTToG4?"
    b"VvBV_zAFPz>#02pG8>HYT~>8liByjN%AW%b<w{`(gP0!S>GwzzeU1K2REv_qZ~0{zyx+yUc%`neS!k@QhRZ`vP8i|XM#oL)>!$$z"
    b"0Iyk9<lKx+Qr0dG$CS5aa>1A9bN}Sk88%`Hcctq}%>9>WVtaPvizXc|j;;H#f9fM!JV!#CpBycRIuEVUZWoVaFM>Dh2B9#C4)Y%Z"
    b"aEV2*=N6MrGa=yeE9_{2fF7p$u~-v9Lx7JWX`4jEVPhnP6%TzUSs*b;!^=3;T8V}-k3te3F;a$Ebd94mD$2&-#8sFO0ls**^k)z$"
    b"=K^y66dB%BvZ`?^(6*AcB4_e;9?7B}upQRzK(b&840d_8bAE=N&#*tL9!C6H=GD!RZt}uyB&S)j10_)&!l9;*wtUKz<HuB;fwcIp"
    b")SrQNA+fW9cy#{bk3Raih#OU%!psiMC=W=d@2XvfCeP2JFw3(f3e(5+-1c#l#$omt`7uTHpSMpBB(;2e?mc?sz3|bDMwFP?W#Ee~"
    b"kR*?m-c#@8{QO66yT<FhWmSYpR&|Nl(rum*4;L@o@^jbD`peY~7>#7hyhWTQE1Ai`vu8!Tj?%C!rMb1YeC?lg+09OuNP`1HogE)5"
    b"h85V-E@z7&1*|xI91YTCdW@OQsTn>yS)R;JPv5bJ{_%5>-bVsIdHMX4Bcr<t?|_KmPyjIiwW-&)2Z9Bk!>7j&9z8O}gwE%v>2FSF"
    b"N51#+;_PUNGZl&$XPa;Vwh%8El5TCo`!o+%0bRc2!}W82c`-j*cvX?C*KyIlIGvrnx|qH4y=}T(m+#Z|&1``h*!~GCH2|;Yr^ioP"
    b"hml*Q16TbxYTkKtD%N;{%2E>oZJ@Dd{@W+Cx??o{PLPP{FvI+l6<9Sc(t6Hd$>z0^K^-Ili?f%?!dwy@RJ?huWFY03by;u(CMGzU"
    b"OveMgSBsIPdBGyYuhbG?NnddP=}UFPxhyca<t>4diJ064vJps3U1<WX%Kj+)u)0%i)C=xY^Iq4II!8*?4)$Kjf{&3wEZX-bSgFQF"
    b"^V*C{L7Qms+0dC;@|s4&u_m*#m&hnCaI)`_{{|~~*qc9~%pWs-?;W8*?rnB7*n(`r`(08XZ!1l%;^-bZsUBP3Bgw5ceh9S?xVxg2"
    b"YX1<-)$#oNjfb56S9s!%41pr~gV?5IgByC8#=&|Q7ON)y|Gc}N!5G@G;Y}0v6TFKz$HZnb?(KW@*7Ijauf6&CThvhh=wjK=o<8T("
    b"3Ll*3ubrm4&HyB4W6cL7wlLP!QwE2b_@|taJIu;I!OUDWJGapSUEiGybna^?#(LB2@;XF@Cc2KJ8zXP4c>%{z6OD$&Ao`)8Gg*%V"
    b"g%fI5M({wvB8r%|O|zALu%YSp<;)H=(1nTfY(}|SEk-_Msi0@wtq9}nO%WD{JF%<IkQUbvk7kRb*|9(EpUcl8v6g!m#3-sVVW*Cp"
    b"ZsQD#lx%&;qqr>TA4MFl?#Z?oR5Omcl{d+D3x(ans){$;$|8a#6-?u><ns$~Q$dnlR?#JFK4v9H)rx}TK(AsYGvt(RwmFh|bWcz$"
    b"iiWOIKjhqb&ElvO6GR3$*$C^Q^3dUJ3jxEFm$hpc2`B5RlTg}`CIZ(Z#hRT!&ExJSA-i-Db*$E$BEocBJ<xTTk~Pi$cnAOQ=dU0C"
    b"@9^=}umAk+UyqyLf42Dj^qYS@>g)un!eSj)`bJ1J<2M3%d33TMeXI|0vc9e~J7QP^866JBJ)u!?_5{bnpLC<)w{)(E7XV6Wrxk@l"
    b"{6T&!#|V>kk}0xk=sTK8uuYH}Ym>#g35n{+9<K<Tb$}3G;|3mszZBVqqTpRhIDl?&V(XY&*J6pe{N@0dsv;4ceJXO;Is~bsbrEi_"
    b"gE%Xa=o-&ytvm&DE*y~3W*rE(Cb!jlKsuX_yo}LgwMrr`_edHmt!oX6FOWEhPPWWm&`96@8PG8C9h$b1O+JZY6R)X3JO{BgZ2K!u"
    b"0PTO3MU;ix@;a{uh)CohiAZ8^7Euvb#eI+_o1{`_BAMF6F%jFtbFXDXRrQ}H<|J@e$zTqqc^Q}RMe~{P=4<T4u!OJ6G%2r{mrDN-"
    b"eA32EHEe8_T~$NAm8olto!Gg$4pFdwo`9Zhyv?I)RfelWOE_-wcxbBu^Wd?NMb*ab-Y`|ml{S50z9Me_2OF>4TY0#C^OtY+AC-0S"
    b"Zi`nosiSR3gqP<EZk=vRi+$#}avkKK!bcIjz?B8B=Ce1i1OE)!z}GnUAXuEu-Yj09FN3-NH~(nqAA@HPC<>$A%x8G7bFb2;{%qj~"
    b"r{{~MOR2^A#r((*5PXB9i#f9TPNiSWmPfB`T6=tcbU{i`7PE`x>+|`^@?Ec<zCq6H$<Yii@CGkuC#P<u=l*j34$1oU>|%i{2F`gf"
    b">^T`@$B8o!Bf{GapS-I<=FE;cpbk~FJ7~M^P(VF4RSOKOqqOkHYT6ZU)Pqhya7ky=nHSUADrdw&+YPOVlhA@>8fpyVcOB)fAfN^g"
    b"**9qYRM}R{X?T0JZ3VU+xk{h<HnrUm981!R@Bix6{*P>NxV=xVwKjfzvq!Ao=;K}SsqAU@TkX;~BlV(}Vjd_hd&SevN8_jZ4$EMj"
    b"`Yyu?eX7pXlRR!Fc>IJ@y-e25CI?L->uIlUu1K55rYZK0KI?427Z;H#FoxzoUXw%_T;5kma4cOJZl^GXbZ_U_^T#2pLpJSY65YM;"
    b"G5&bT_o<tfA5gWM>8-1+w@ltVB-=X7l-6Ct<FIeP8gEA1KT!L**D+S=w&^3QbatadKf?JBaAl?qFqWFxbwy9K3VH>Pw}_-chNqvM"
    b"AXbx#(0OdTX+^bGUAJ%wH)Aq2BR`N&lc{;u%f%`Oqpe%9X~ec_`n&(oYxJ4h;A1fEQ_%<trz7@S+S-ZB16skSy}%)m&v{_7$cUau"
    b"5qpz-pJ7o`wJNZ{68Q?^*+PQ*BrrEGbNAFX3Td|Tb5{_wV}NdA(iW!tMm+^b_WHHy%T!vl??jH8u7h&!IC^4sg1P+1S83OAxOy<k"
    b"j9*h6Ew-&bC`R+?iCF#^fOkNQX7f&`k!^0XaqmuN%Z|lP9Vx}!J0K14+6H*FOCDw`Zxe2}Nw!9R6tUN|>|jV<xN@eD<*diLi9%og"
    b"%tf-OBajo)-RhxQ&88kgsZM;ikW(kyT~(%&*<ntCx4@-q+dJRDvi(qk`0v&S`TN@Tft35`eQ?j|(;o$4k=auFs<sC%Nhx;5Qwu*?"
    b"E}pt2pDrQKQs&UPdfEvAa1`DsC*h5qC})3MOtT?F{5a|fg3-b3w{_gn^K{%h{3Rv-nGS}anin_-f~hgJJf7RLXC2hDm!!}qlbRhn"
    b"XQh43$JNjy?Bqg@8H2`puJGA$m3S(ev29Jrr`|zl5&BuhQBq3kP^p|7VwM3+jyfZ|8?gP<99qU2)IQgyAcLogj;R6LuQ(Yv7bPeQ"
    b"(<ChQ)?Itb94>D0eaXTM1D-i_X@M6`%%h2xbjH>mupYVSHn#nzziMM2D`0gC>ZkdTb;F*!aO@ru-!hcWig(mtO_se;hv~j|drm4P"
    b"*XgY0%tR=7&CybayFHZ?R2v)-O%G{0M&95wk-VU@-O0qDpPcj(nmR<+A?mhSF*zxu(MAjZNd~K;Jj3RK=8n<bg}?!}WYb}5y<8LZ"
    b"osMAFDk;1*j?cMQp3#;|cM`!TU1BQo^~t&5(}NJPFDrUfczIt|@do{<@;vQAp>w7zSVIfn4QhHw&W){hMHbZ8Qjz<u+Aomh&}p*r"
    b"y-D_G<0%`~2@;go;WvNz_L)9bz}&X>NL1at(2X^nMi;y0<EqXI-NaQ$?sTZ#9MzVy4k57ROx}*Dm2AyW;g3LfQki^|G0y*#`q1-4"
    b"Z9osywuubUD%rG7J*YIeCb2;+Y}q>Y7e{8(sA)z$_?=qPYK(CkLxF171|HfDmOQ?Tqa9(2^PpnmJ%F-SZg8}YQM-`mns0*LE?IRj"
    b"<>C$?6=tp4Wo@le*0#3}QaQFKMJsQlLkc@UGn%y257VE2RSeTAzd<6~VSU|ioFj<hZN8gQ-rxcWDcTh{v-2tq*JY2oWUb`PpgowQ"
    b"73<Hxsy{%hqg5)po=MhISLKI_iw!>8v_3<;b7zT6KrCswi=sGQ@mr3N6~*mOQ)o8XFhRq=Y~uPrYw#!w=oOvtf$Oa>Z=W7?rHHp7"
    b")mv%ZL5IAJEr0U5GXreWkw;^0LW_j%Viy-0l=V*_R}j$46lwMWzzVpIQD&jLlktjtH1r`>NmPyA8G(C`o(Sc2-Ef}<^gDe(?w~la"
    b">>3mJA~Gx1wGmKou3x(|ZY_p_bxYvRy#5eM=C1yMO610hIN!h<t5T|)ovLo_>2$Pa5L@olir&7WstGkloLXV)Cu(kfQ;$G)XP>qO"
    b"_7?)`5rD0;MRkHt%8n`%%sYRNoVCl!?yo@V6n)g&5L|rX-hq2C>=JSy(`|^c3Ek5X)<yx|g28SW6KTw8c6_(VssMaehD=2~9#mO!"
    b"h3^L;u1{Iwd)Vqn*aO-XcwHfjcSsJY@>;fVS6%1W)zr?~TPkeQ$hN|~2<RCg_!Mo;J=NOFcp?(LQzkgM922CBVCX(rhsylPwt1SM"
    b"`fcvsA$QE|>KS01Y&#AM<U@2zSvnF!Hn>1zG^l-FeDJ8t;m-BI)5l?DP2?QyR7aT`xQ?_AqLB`>Be0HxWMZk$;VLEDVXReDtNoW5"
    b"g0QHPt1zlMio1R>n$|{BCgOE}QstgxxA=Y!i<}HRFGiRunj<C*^o@Mf>Rlv3Lw%F4;xtI|1JyZ5bULbE!(}u-h&LiUA-o?a`C~>0"
    b"Y40f9R>*p=%bpa9lP95}82X6ZK$Vm@1S8z`#f5gK2fHl1MJ5W4)0D`zpxJ`1dXa=wf1Ts?d3@z{a!b!6iSm?Ii>d1)N{V&+3tAUw"
    b"&fn$lXR}#ZH$=CXJ!nRw1vzR!MFbYa*=?L6EnJ%q2xhq7v216cHoV{AU>u9*tFG?jiQwCN$}Lhhv5AjB1v8>qHl|wy!L#9p7{4L8"
    b")$JXh?iYKu`c3q=r;uuyiuz-eMSxb9izZB?@)gY&Z5nVN_UZYnSN<_*U@p@zy1C5pY0{b%>`_*)ZSNXpR}5>1xjEycInNRO{>jHD"
    b"y&V46x8F@np(FRz<SK2B-!!1G9wwLf>Qz^_3=W6*GK9$X<1_Daos`m9*$9vvMCu#a7fYo3n@{F22Dlo<B`_X`rpyWx;|k}M-Rb&q"
    b"*nG8mdfk3T^&Rb29$R^j4{-Pl146a|968RQqT_R$jC9-$qdc8R`S`K-_8JY04`J!8@+_9`a->SLzF1W&7fRbiW-O+IToK(okR#)!"
    b"-3mQ+SJkNo>bS>szFS{c%oZ3qcFs!%=+Y$a;zuFxGki!2IjugqN~mY<9bV-H)>Esb^6-mwhBNCYz*prGJrtpu4|#DD7YFJi-nkY2"
    b"mL)xwISsRnB!)01(}OygguP8PCxdR2zY1}V5b2TFd#fh!rD<Xk8DQiwIXd;K2%Eol+p<F1d{aNr*P!@!z}7ixrtSTP^a<%;=d+zQ"
    b"w^tmVZ{y6r+j`$UrcU}6do@KiaXA#b`CRO-Su0ubQNiYpT5|PCK@So_UuZ?I%5{|tn_ke^A`V)Gc)5=rc(~ifMacq?o0v>4+N*J4"
    b"X`Qo+ebHBq%aZKkI{ee)G`x=s@2bc*9+ROYv-bfV>`f}V^5Ea*oWdu6naVt_@3(n%9hXVjpGSeZciY5>`|&^$*yd$YDR{i{&-^*E"
    b"dB@)D^zH230`HYOG=I0lMo9mTYn^!ifgf>w#*hER9=F}VPrsSy*-yL$a_UHuf9H!X5XzG<MQpJLkLIYU+TFzen9Hg6B0V=x($1R%"
    b"ZB5N)+{ooeJb2y8MXNodfCC%osI@K>4@(;D8B#Cvob0RT=3C>oMB{BYwGZ~So7#kkaN9fUNN~f5%d2YHSR_#CWkKwO;Y(1W+F6H8"
    b"i^tiPK0*?wBLD_$SB$$H*(x!JE2q`qdYzeZ3gRnd=DTab^zmpb!B9+4HH~KtvpWyu<HWpNqEik*q>%$W(kJ9Y2R$M^QhY%h?}369"
    b"PQ1DSA*Wq<7Q(3ib{9koK)n#^vG_@XU5aM)2z=>KBSpYEI%14))GEH*t%C^K8Wo9G)%3hGK)-_y@2x1dMUqvD6u^3#1`x^tnBD5~"
    b"F-He!67IErBLPonj$F%AP&L~jvrVgsBYbIsVegMbNLqG@uh|RA7*EVlW%N&cLlTY!?W(*!P!iA3a87MZHfxcM92BNBHJi-YHhFQ6"
    b";Y()-=uvw$PrH#HQ_}EU6EbAGLBuER#-#d=$8OIhE1>SVL?}awoGbgd&YlD#ddP<ii=@P|!y6imtJuKp0_qE^*un_<J{gU-<>@UH"
    b"TVuG&cbVo+DiMQ(7Q7aSCcOyURJ=r5C<^tSp5ZI*@HXA2Qy1bc)TtlAH|h{o)daNkZ5C-E2_T=dtO7oT#<NMHL8DqOWmByFs><`t"
    b"t%6@nSzGL10aU5*u%A8S>`0RsNN&MkMoh3Xz>&nV?AlB~M>AG)$$%{!?JMaT8MQ@I8bMX|grf!A7WrxyK^rpcGPMR<SXT?_YWiGl"
    b"l0vg__g1+0|2Ag@xasdEJ*EQ)b6`bBD+gC}3;uZT0t`xhCZKMQzA4L3xwFwd(NB2*C(~iPThHkYkhG6`&k9dPeK4`gFsKLXNcnHH"
    b"dz{K@lG<q-CEY11H%*rY>QL;v;gr`H+?<Tw+(RS4O^fzWq&>!dkKu33L%7@0<RQ_Mko}Ersl3E)ve+YC<2rkut#&>)smjf#La@E0"
    b"p&Hy-a#U8G+1&9Yo6_RB9z8Y2=dLuGVa0vDAp^Y~SB7!U4?v&?y#_V1Tv?gGCsZ`AT&@%TG^3hp8$Tf6gUKXXG9a316P`igsT4GW"
    b">Nlv_xs!q9SgLGs+dN@_ePM&kP}vlgs($qkHjx%azlSam2Fnm_zzs-)IuM5LSo&at7_Q+>LtF~>gR}DeMruD>N^XtB3sa4#@E>8e"
    b"!{>Jqt2&ujOwdfZOH|sj(e1Am{vbxz-ov)rd6A*{*rpp>Bag?6t$oOl>Z;FJ7-2t#d<>&{VM`{2*0#d+x`@|!VMfib4tzar_EB^T"
    b"LA;v`e;9x5YcjT0MR-Lv7Sx$ULZT0s52QZ0E>4qma+##cfFn=91~d*b1~?5rp*t!_ZaD4|Niw@k^XLYuincNUZW0(bu;`RLFBY9b"
    b"w`kYkwxHz`(4lgZ-eXSZdP>93aPPhG!g~zNZzlalE`P_gzA<zYhs92lw&Ny;mBoW7>>Jec!$RY<8pYG4ga+^yzs+}LU>L~&9W<mT"
    b"O8&-y3sPE);K?wZ^!uxzi6R`67lAxd##KDR>32<4?P0yv#|Jl>L)el^ZLfl`_mlw;&Y)^XQFhJY$Cj!NYOsrNoOI*Ue!5Y;$Fg;n"
    b"t9+ZM`5ODn#V)(d^BWxLCHH9Jgxx$s^SX>0`uZ?F>|ZDGZHPm>tN5;qenfY(LN1m45quW+MH=b;$c{|8yF{}YGJnF^b@b>WV?-7#"
    b"g~PKXI19f09@<vuP$g86iG8>Y91_5|oMC0UFczuq!*K8E9)=>hMLL*lUC8LkmgIWfNO?|#sfI2Ye}pEh1vol&#Wt=8hkbQ4gG5DG"
    b"XE~lku-(O~W|Lhxx&{*hdKM>{Fhgy`7)BE%&3<HwhHGC7{5V^YyNkPUh^}Lc^DHnG#R5)1QB9sDDys78Zyev@R2W4IY;eXXt5638"
    b"nTYx<RNR;OE?Yq^S998&?diE6-F48-Q+_XpV-(AuCfUu{6P#Y=8om<K?W-xTo-}?4?i+SLiQ;YusBHh0<Wa6;=#PWuNWcdGg}hkd"
    b"4RlK9uzn98Ay8)+;>|321!9I1tLXv2se3+s|8KpDvHd|p0)piqVQr(Q|8BX~*mUMzbE=9=#HEYkK_;YV)=h`bjBmKu-SXa0S=|F~"
    b"AhlY@W3<gN`&we5ySf&*R4wXpKm~{wF{#MRV^jL3Q}OeBeii^;%QQF$ibCeAJ?XgU1}Hm2<p+-+D0J@Bpqo3UfPcedN<kt(N<kx{"
    b"SSISA7ZcPkJM87^8T|NH5;EB<Xz$4!6ceCA0C5>aWfGH7L|XCi^0WB@ye#<FfT-AONnGQs#go3E89RYGJJsj`TQ2zO=T1@@?!_ox"
    b"isIt6&)iEX;%yq<Ti?HH9nx$!Kp$9o9O@DuBmOe3$E~^{Mi7u_NBB-XATv4&sG7cwkE?#}t2Kh8EOhHlQPHlTi+iX++q{h1^<B$|"
    b"-RRJ*HwPM3afc96$x49pC>{knWc8XX`o}%d^C?V}ZNOj~lFSS1K!i0RyXJr{{53c1nC)DeWN~Rh*Ua#3i0M5Y_%5ssU5kY!Dv>pd"
    b"_tJB`fd4iAHvy|D;?<5WO(X0@_yiYyeO-E~;w}MgK{rORild;ptxP*J)hw;^3+n4Q!{diup^>cOlw3ek-=%RCrs-uE-C#{f!$d88"
    b"cRe@Bbj#)KYZ{FpTR2G&0{vRWXvEN{6r)RH_8Z}#h|6oJM&%8)BP`iIY^RCnDE2KdZkP)F0`=7%=<+mylk^l4=O1w>lyNk`+xryw"
    b"cUkNvrlEfDz4!E6&=44g5xtml6jM*F6x~U!H+Ai9YtFpUhf1SbuaM*)O7(7Tj;4+6a}P21Z@wEeZaz*BfcGXx93h$v{$zE>a*o>E"
    b"eVTtuPW-J?jk&foStC<E-D6^R1QB1Il!}T&O*qF!Rj+1p3M94G2QsxeE<ZGf1X_!P213b-R@<sNIts+;>>2aX7P?}FzAK(=arKB1"
    b"8O8dpe!+VRtSC;QWyC4Cb_fHnXD{ou$B)rVd0lhrft_RDNxtZP)NZm1u`N2-ECEAb$)S2)X#~`SbJdFz)WPn6W3vFSQ_)1wKONrO"
    b"Ur~FDwEXIs_cP}x9G`oS9<_hI@L!#riHcn8*5Lvv+9SM^;N|@MM{m0(r@fX;$DrTjl;9>R5^lE#6L0z2KLaj>qr#h?BNwHiMs=N@"
    b"qc%Jj>3w9kPF_AAvt_GIlDV`E)7P!@Uc7rVTP)_M3sXDMgZ7U{kCeMytiD6N9|Ws@@B6><LRR#{|A&8cfjV-P7ifxpc<^dIJ6m$n"
    b"UY>jZ>*Qc6aGu!69%g*8n7#5bo)^dg`EiDL;~LslwiVGUHx4J0UVLc+p2&M*E%n*y68TDvZ_M5MUZRrZ@%;R)ck2J-pLz?_p83i0"
    b"-E&h(<nSCR3m(tU-*|7%Pfw2C$pxD;2+KUBhc~lp>`Uj8$e&M<p|EGbv<A7O!MSj!_9R2-8Nz^Wl^MW*o*^tUU_+U)uoK)b8Ty(Y"
    b"RVcq?^pwxT!&V6+HPQe%uBs$kA08kKKB*tpS%h9y?Bd!5MI0RpVNLb#Xi7_5_Csw!nmEcAqcx%m>!o-@dwC8`SvfzoX<wWFN*l*b"
    b"9uHNC9xV1MzSakNHMIB~GLi<WB;^f5S1pRBf*$J9o?8}NhE;SO&|y7Wu=n`SE+_utKTPpNzzF8hK7r0k#%<+F*CFG&tXv3Qsz)CS"
    b"?rYsoX=;W$O=_Y7C7o>WK^}<({&s$H#usS6RwJXjc<nWVM^ef}Prw01s?bS|gy&^eEz~-!npc*rcr139$$K*G*_ytsracYb>$07Z"
    b"VA}?M?V@JJKNR^;bgRCM4Z`_W$e%;*jcs|dNce;1q<f$c@Y%Y;1imO6Ws}K7X-srR6gDKFE*99ZgG&D!uXwhKJxtU5!$GZe_tr?V"
    b"MiYB`FS#o8Go73*{5kqeZ%>x5>lL&wM9eO-le{!4yNfr+sN~*P+WSg-Uuo|v?R}*$+gJKBZRlRZ?=}2h!|yfx7d;y`t;y2q0u9%5"
    b"(}f|sK)M=mqO=+NS+-{S=NOI}KO{K!e>(rW&nA-%WGLUJ^z&{x8YQCbn6i2Nw9W}>*zn;ZB@<RRXF7<cBEk0d8FwN=_h}JdaSyAc"
    b"N_irtU-)9^8$=bkkCc0g;QRr>8jq;Es#~6hdO0S|kp$es=2i~wS$iIt$dnz!!98pzwcS1@E2!UX+5zxVRL&Et@8TFwrJrzy)C0gA"
    b"2XGBhyv7CS8wP9`^o$19<xOg|rt8g4TmT!)PF(gJ%uZZl64-TZj;qWR7U;84^t_I*tzmDq|4Zf~P#86Th}F~IQL6CZ`P^gB(y}Oe"
    b"#+ZL9vBFB^b6>6=6Q}#ZT6@0C@#H**){=|PXX|FvZYFbo<#K{o<4{NArtnU!hPy=H^<U|QOq{RRo&0fco2S_hIgf?O9b~t5i{2!e"
    b"T}jVcw^Q=})B-cQS=_;l106Pw(=gAiWyI!~R6xOc7Zxk2%Pp-lZ#!3K%nCr$KV}7>6_hGas{ejs|0SC(nhn$^Klz|%IB*$3XS4=<"
    b"P_U`oG->DpD75g&E_R03y*e#auY<KqH=Wh5E*Ir$7_l4BB66>Flg<$)tbu@)k={6mi*@VQz2RaQo@y6;kC`tPGX{+dPC)i>867Ul"
    b"Nz%s!jn*aQ{UMeAOO4M|?+0^?>>Xl7?KYk<SfBmMpB&2@%dHFs?Gb>vIe0pOO+LM%7Dvxy)T;DWZPcpt$}rIFCm8ATJQ#0u$cKOM"
    b"eraF`(mGg<z!0zfg1wC)1N!suRrfghJ#l2CtslJq`iFzigZ5+tFqfdOI~xF@>)!2fa%_V>acz7ozyNQS7Vqo5lG4g;uJpCawX!Me"
    b"v9aAVe9<p(;qiv)lh)ipN{d;#_%CO^Fe!Dg+R2va5ZXd(jD>iK&k(R_7CnTnnpc<maoYpZ0+70u0T`LR=k}y<ly5d+wi=4ihRq;="
    b")?5sTs>!tQbmX-Mrwuq8Y1v{EC}0gu)DwJ&=5Y1NF&YHVmX85cEuj{oJ^1ZmY6DYFUba95i`YOlOcQ(+bbpA}4EjQol~+TE5vZVO"
    b"TYe8c1N3S+SwOB!YJysx;e*lWG@m97_k<k8s1Ni2J}`s;LI{dO`0b&ofhHs`14Q*j3{Z{l;%G;TRz=u1YrMmx2SjBaAe>|(0Ghq{"
    b">>;U!WJgwdIBLiZP^|9)$S=#dxDEUJk|3iVkc9YvaDoT{Xb$4Hho~B&puF@jH59RgYI&c9+cFN~tE)JwhM`sFH2|;@D=o$(S`BOm"
    b"aNUE~3|?7ecKB77ax?rvSX9YX*cZfVZo^%HmYIz$Z>i1BL0`^$I9t05oY0*72C$p~(wAu%-CX84Nu>{lx#B%Q+m;5g)V>B_X<c>?"
    b"JT>q*Dd~|05*nbz)NDWH*c9#otGX-*jQS-2DXVgOIH}>($Vd++fXr&iyx!Cv{DwTx0W0PrpWX}R0vpZxwm_#`F7L%{4@T2sxhO81"
    b"wQ^Mn14KK=C-nv?%&7-VK}L%7RFKx0Hw0TXXK@$|Zmm@wty?1PvuETG4mq8cJ_ZlN87LRp<{3WAtM?XVq0wZd9Xc1I1Fr7p;0?nc"
    b"p-E1<03K3$ZD1<nst?F<YVk-ap=LIQR$#nrhZ-aAQ-jqo;Q1TIR=<`%Og+&@Mtg1Hq%Fi8P4$>kWs0iLnNspH<cV6fLCO*}6&<Ld"
    b"25f-RG8|1)X?NM^iuA3?encvF3ys{92du$*%51O6M%QGfymwb^W|#SH-4++E=9>Dh;L<-CUdwPi%|?^no%BJQMBk$(hf%6Z)*rbi"
    b"4_UMIli6Ogjj!3*xEoEgDfUV9Y>Sg-bKH5+;c^{^tC4gXWi^I2Bb;nUKOuJKZZ!^D-i8tG-r|R;sa$2V*G^+<CpLmc&`Xq)t48Y9"
    b"Z>fvq>J(?oQI(~-RJlFrZQ{}=SUaua%iTJNdMBRq<$I_!t~fZFxc9)YbSS-#;HXz^c`@nNYGF!)Eo}=0c|=<s4Mv;5Y7p>vP6ib5"
    b"q*^%k<hci_4M+uv+2U1E$R4^ld;K;plHthZI1K}C%gBVWmQoMfJ{<R;wE`_CFl)?$W$Yna6=7B;{d3h7tcHP><7C1ZN2-TyKc0Kw"
    b"S^<}rm^E_YLiW(zpt9?56zKA-hC!F(WP%w-s)uero_pw8L6?`9HFV)Zri}FrO~W=l^V3<`KH2EBD4Zcq-$9w?=2ClrX|l+fhzvR7"
    b"9V#mb4Ls?k!=yK;45zZlL`s-B^4SB=1U&0=T{Pr&P)w8TW)KW1gZ>aC<#n(j1ZwEnmES|o2stVzE4ay|c2GkYCAXsuL0iM4Kj3N>"
    b"I?U8GYS_7O*@MprzD875_yefzAh?RRafXZbUE+cG^oJtPMh7IGP7TRE-1g8kLQ@cz6+9IsEVU#)U#Q$&{uW30dZ8#zw$&i4!VCxK"
    b"Pl%sZ4MGJpnspTZdtjS&E+{uU1#Bp4I}O^V;r+l#5M?oB3Pd>QCoY6UH~q2Yv4^F_)Q3vSa^fQs+d(hi#>If8$1a!t0Bo7)@Y7PM"
    b"Vd%<f4@M&xIbm7h5u~?+<j_bCz@|SaP0^MvnHrYvy!OB}0@FTXqb*<u&D$jY5G2T@y&E=d68Q87C(lNQD4tFY&pzDt05t+s5SJA~"
    b"6(t-Xx{foZegk$s(QvpzJO@G-U}*#%P{si1k!smP-45!I=<H#yFYPb{N;D%I>OzQ&27<ljW5ixfXn?gdzdeBM0NlvS9<@Lb3e{i#"
    b"^>6<lJ=3pL"
)


def _load_payload() -> dict[str, list[str]]:
    payload = zlib.decompress(base64.b85decode(_PAYLOAD_B85))
    if hashlib.sha256(payload).hexdigest() != _PAYLOAD_SHA256:
        raise RuntimeError("frozen Brain v1 migration payload digest mismatch")
    decoded = json.loads(payload)
    if not isinstance(decoded, dict):
        raise RuntimeError("frozen Brain v1 migration payload is invalid")
    return decoded


_PAYLOAD = _load_payload()


def baseline_extension_sql() -> Sequence[str]:
    """Return the extensions installed by the original v1 baseline."""
    return tuple(_PAYLOAD["extension"])


def baseline_schema_sql() -> Sequence[str]:
    """Return the original v1 table, index, and function DDL."""
    return tuple(_PAYLOAD["schema"])


def baseline_rls_sql() -> Sequence[str]:
    """Return the original v1 role and tenant-policy DDL."""
    return tuple(_PAYLOAD["rls"])


def validate_frozen_baseline() -> None:
    """Reject corruption of the historic v1 DDL before executing it."""
    digest = hashlib.sha256()
    for statements in (baseline_extension_sql(), baseline_schema_sql(), baseline_rls_sql()):
        for statement in statements:
            digest.update(statement.encode())
            digest.update(b"\0")
    if digest.hexdigest() != _DDL_SHA256:
        raise RuntimeError("frozen Brain v1 migration DDL digest mismatch")


__all__ = (
    "BASELINE_VECTOR_DIMENSION",
    "baseline_extension_sql",
    "baseline_rls_sql",
    "baseline_schema_sql",
    "validate_frozen_baseline",
)
