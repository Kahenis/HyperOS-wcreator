"""
HyperOS-wcreator - format des cadrans Huawei (Watch GT 2 et montres LiteOS).

Un cadran .hwt est une archive zip :
    description.xml          titre, auteur, taille d'écran (HWHD02 = 454×454)
    preview/cover.jpg        aperçu 960×960
    preview/icon_small.jpg   vignette 390×390
    com.huawei.watchface     le cadran compilé (voir watchface.py)

Format décodé à partir de cadrans réels ; voir FORMAT.md.
"""
