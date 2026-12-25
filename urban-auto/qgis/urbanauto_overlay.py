"""QGIS 공간처리 스크립트: 편입면적 산정.

설치: 공간처리 도구상자 → Python 아이콘 → '도구상자에 스크립트 추가' → 이 파일 선택.
이 파일은 urbanauto 패키지 없이 QGIS만으로 동작한다. P2 결과를 QGIS에서 교차 검산할 때 쓴다.
"""
from qgis.core import (QgsCoordinateTransform, QgsFeature, QgsFeatureRequest, QgsFeatureSink, QgsField, QgsGeometry,
                       QgsProcessing, QgsProcessingAlgorithm, QgsProcessingException, QgsProcessingParameterCrs,
                       QgsProcessingParameterFeatureSink, QgsProcessingParameterFeatureSource,
                       QgsProcessingParameterNumber, QgsProject, QgsUnitTypes, QgsWkbTypes)
from qgis.PyQt.QtCore import QVariant


class UrbanAutoOverlay(QgsProcessingAlgorithm):
    BOUNDARY, PARCELS, CRS, SLIVER, OUTPUT = "BOUNDARY", "PARCELS", "CRS", "SLIVER", "OUTPUT"

    def name(self): return "parcel_overlay"
    def displayName(self): return "편입필지 면적 산정"
    def group(self): return "도시계획 자동화"
    def groupId(self): return "urbanauto"
    def createInstance(self): return UrbanAutoOverlay()

    def shortHelpString(self):
        return "구역계와 지적도를 중첩해 필지별 구적면적·편입면적·편입률·편입구분을 계산합니다. m 단위 투영좌표계만 허용합니다."

    def initAlgorithm(self, config=None):
        poly = [QgsProcessing.TypeVectorPolygon]
        self.addParameter(QgsProcessingParameterFeatureSource(self.BOUNDARY, "구역계", poly))
        self.addParameter(QgsProcessingParameterFeatureSource(self.PARCELS, "지적도", poly))
        self.addParameter(QgsProcessingParameterCrs(self.CRS, "면적 계산 좌표계", "EPSG:5186"))
        self.addParameter(QgsProcessingParameterNumber(self.SLIVER, "제외할 미소면적(㎡)", QgsProcessingParameterNumber.Double, 1.0))
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "편입필지"))

    def processAlgorithm(self, p, context, feedback):
        bnd, par = self.parameterAsSource(p, self.BOUNDARY, context), self.parameterAsSource(p, self.PARCELS, context)
        crs, sliver = self.parameterAsCrs(p, self.CRS, context), self.parameterAsDouble(p, self.SLIVER, context)
        if crs.isGeographic() or crs.mapUnits() != QgsUnitTypes.DistanceMeters:
            raise QgsProcessingException("m 단위 투영좌표계를 선택하세요.")

        def geoms(source):
            tr = QgsCoordinateTransform(source.sourceCrs(), crs, QgsProject.instance())
            for f in source.getFeatures(QgsFeatureRequest()):
                g = f.geometry()
                if g.isEmpty():
                    continue
                g.transform(tr)
                yield f, g if g.isGeosValid() else g.makeValid()

        area = QgsGeometry.unaryUnion([g for _, g in geoms(bnd)])
        if area.isEmpty():
            raise QgsProcessingException("구역계 도형이 없습니다.")
        fields = par.fields()
        for name, kind in (("ua_gis", QVariant.Double), ("ua_in", QVariant.Double), ("ua_ratio", QVariant.Double),
                           ("ua_status", QVariant.String)):
            fields.append(QgsField(name, kind))
        sink, dest = self.parameterAsSink(p, self.OUTPUT, context, fields, QgsWkbTypes.MultiPolygon, crs)
        total = count = 0
        for f, g in geoms(par):
            if feedback.isCanceled():
                break
            cut = g.intersection(area)
            if cut.isEmpty() or cut.area() < sliver:
                continue
            cut.convertGeometryCollectionToSubclass(QgsWkbTypes.PolygonGeometry)
            cut.convertToMultiType()
            out = QgsFeature(fields)
            out.setGeometry(cut)
            full = g.area() - cut.area() < sliver
            out.setAttributes(f.attributes() + [g.area(), cut.area(), cut.area() / g.area(), "전부" if full else "일부"])
            sink.addFeature(out, QgsFeatureSink.FastInsert)
            total, count = total + cut.area(), count + 1
        feedback.pushInfo(f"편입 {count}필지, 편입면적 {total:,.1f}㎡, 구역면적 {area.area():,.1f}㎡")
        return {self.OUTPUT: dest, "COUNT": count, "TOTAL": total}
