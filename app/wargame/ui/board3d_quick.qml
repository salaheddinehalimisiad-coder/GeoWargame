// Scène QtQuick3D du relief : importée par Board3DQuick (board3d_quick.py), qui expose les
// propriétés de contexte utilisées ici (terrainGeometry, unitsModel, groundColor, originPos,
// camDistance) — voir ce module pour leur mise à jour depuis les données de la partie.
import QtQuick
import QtQuick3D
import QtQuick3D.Helpers

Item {
    anchors.fill: parent

    View3D {
        id: vue3d
        anchors.fill: parent

        environment: SceneEnvironment {
            clearColor: groundColor
            backgroundMode: SceneEnvironment.Color
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
        }

        Node {
            id: origineCamera
            position: originPos

            PerspectiveCamera {
                id: camera
                position: Qt.vector3d(0, camDistance * 0.55, camDistance)
                eulerRotation.x: -28
                // Plans de clipping en valeurs littérales très larges : l'emprise de la carte est
                // en coordonnées plan (mètres UTM), donc la caméra est à des centaines de milliers
                // d'unités. Une liaison sur camDistance ne se réévaluait pas de façon fiable lors
                // de la mise à jour du contexte (le terrain restait coupé) ; des bornes fixes très
                // larges garantissent qu'il tombe toujours dans le cône de vue.
                clipNear: 100
                clipFar: 5000000
            }
        }

        DirectionalLight {
            eulerRotation: Qt.vector3d(-55, -35, 0)
            castsShadow: true
            brightness: 1.15
            shadowMapQuality: Light.ShadowMapQualityHigh
        }

        // Relief : un seul maillage pour toute la carte (voir board3d_geometry.py)
        Model {
            geometry: terrainGeometry
            materials: [
                PrincipledMaterial {
                    vertexColorsEnabled: true
                    roughness: 0.9
                    metalness: 0.0
                    // Pas de back-face culling : garantit que les faces supérieures restent
                    // visibles quel que soit l'ordre des sommets du maillage (évite un terrain
                    // invisible si la convention de winding ne correspondait pas à la caméra).
                    cullMode: Material.NoCulling
                }
            ]
            castsShadows: true
            receivesShadows: true
        }

        // Unités : une primitive simple par unité, cf. board3d_units_model.py
        Repeater3D {
            model: unitsModel
            delegate: Model {
                required property real x
                required property real y
                required property real z
                required property string maillage
                required property color couleur
                required property real echelle

                position: Qt.vector3d(x, y, z)
                scale: Qt.vector3d(echelle, echelle, echelle)
                source: maillage
                materials: [
                    PrincipledMaterial { baseColor: couleur; roughness: 0.35; metalness: 0.15 }
                ]
                castsShadows: true
            }
        }

        OrbitCameraController {
            anchors.fill: parent
            origin: origineCamera
            camera: camera
        }
    }
}
