import {
  AmbientLight, BoxGeometry, CapsuleGeometry, Color, DirectionalLight, GridHelper, Group,
  Mesh, MeshStandardMaterial, PerspectiveCamera, Quaternion, Scene, SphereGeometry,
  Vector3, WebGLRenderer, type BufferGeometry, type Material,
} from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'

export function createStage(element: HTMLDivElement) {
  const scene = new Scene()
  scene.background = new Color('#101c35')
  const camera = new PerspectiveCamera(35, 1, 0.1, 40)
  camera.position.set(3.1, 2.55, 4.4)
  const renderer = new WebGLRenderer({ antialias: true, alpha: false })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75))
  renderer.domElement.setAttribute('aria-label', '可旋转视角的三维姿态回放')
  element.appendChild(renderer.domElement)

  const orbit = new OrbitControls(camera, renderer.domElement)
  orbit.target.set(0, 0.9, 0)
  orbit.maxPolarAngle = Math.PI / 2 - 0.05
  orbit.minDistance = 2.5
  orbit.maxDistance = 12
  orbit.update()
  orbit.saveState()

  scene.add(new AmbientLight('#b8ceff', 2))
  const light = new DirectionalLight('#e0f2ff', 2.4)
  light.position.set(1, 7, 5)
  scene.add(light)
  const grid = new GridHelper(12, 24, '#3c629e', '#253951')
  scene.add(grid)

  const body = new Group()
  body.position.set(-0.75, 0.96, 0)
  scene.add(body)
  const outer = new MeshStandardMaterial({ color: '#4079db', roughness: 0.42, metalness: 0.22 })
  const trim = new MeshStandardMaterial({ color: '#b0d8ff', roughness: 0.35, metalness: 0.23 })
  const limb = new MeshStandardMaterial({ color: '#588ea9', roughness: 0.48 })
  const teal = new MeshStandardMaterial({ color: '#49e4c1', emissive: '#0c6254', roughness: 0.3 })
  const add = (parent: Group, geometry: BufferGeometry, material: Material, x: number, y: number, z = 0) => {
    const mesh = new Mesh(geometry, material)
    mesh.position.set(x, y, z)
    parent.add(mesh)
    return mesh
  }
  add(body, new CapsuleGeometry(0.24, 0.42, 6, 16), outer, 0, 0.29)
  add(body, new SphereGeometry(0.19, 20, 16), trim, 0, 0.95)
  add(body, new BoxGeometry(0.20, 0.13, 0.055), teal, 0, 0.39, 0.23)
  const arms = [-1, 1].map(side => {
    const arm = new Group()
    arm.position.set(side * 0.28, 0.51, 0)
    arm.rotation.z = side * 0.14
    body.add(arm)
    add(arm, new CapsuleGeometry(0.076, 0.43, 6, 12), limb, 0, -0.24)
    return arm
  })
  const legs = [-1, 1].map(side => {
    const leg = new Group()
    leg.position.set(side * 0.12, -0.02, 0)
    body.add(leg)
    add(leg, new CapsuleGeometry(0.10, 0.64, 6, 12), outer, 0, -0.40)
    add(leg, new BoxGeometry(0.17, 0.10, 0.32), trim, 0, -0.89, 0.06)
    return leg
  })

  const sensorBase = new Group()
  sensorBase.position.set(1.06, 0.85, 0)
  // Estimator uses +Z vertical. Map it to Three.js world +Y only for display.
  sensorBase.rotation.x = -Math.PI / 2
  scene.add(sensorBase)
  const sensor = new Group()
  sensorBase.add(sensor)
  const deviceShell = new MeshStandardMaterial({ color: '#218f81', roughness: 0.43, metalness: 0.12 })
  add(sensor, new BoxGeometry(0.54, 0.39, 0.14), deviceShell, 0, 0)
  add(sensor, new BoxGeometry(0.22, 0.20, 0.05), teal, 0, 0, 0.08)
  add(sensor, new BoxGeometry(0.10, 0.10, 0.025), trim, 0.15, 0.09, 0.08)
  const measureUp = new Vector3(0, 0, 1)
  const tiltedUp = new Vector3()

  const draw = () => { if (!document.hidden) renderer.render(scene, camera) }
  const resize = new ResizeObserver(() => {
    const { clientWidth: width, clientHeight: height } = element
    if (!width || !height) return
    renderer.setSize(width, height)
    camera.aspect = width / height
    camera.updateProjectionMatrix()
    draw()
  })
  resize.observe(element)
  orbit.addEventListener('change', draw)

  function update(orientation: Quaternion, state: number, t: number, impact?: number, gap = false) {
    sensor.quaternion.copy(orientation)
    // The second model is a state-based illustration. It has no measured
    // joint angles or translation. Tilt only helps scale the schematic lean.
    const tilt = measureUp.angleTo(tiltedUp.copy(measureUp).applyQuaternion(orientation))
    const ground = state === 3 ? 1 : state === 2 ? Math.min(0.84, tilt * 0.52) : 0
    body.rotation.z = -ground * Math.PI * 0.48
    body.position.y = 0.96 - 0.69 * ground
    const gait = state === 1 ? Math.sin(t / 145) * 0.28 : 0
    legs.forEach((part, i) => { part.rotation.x = gait * (i === 0 ? 1 : -1) })
    arms.forEach((part, i) => { part.rotation.x = gait * (i === 0 ? -0.7 : 0.7) })
    teal.emissive.set(gap ? '#59432b' : impact !== undefined && Math.abs(t - impact) < 140 ? '#e17a35' : '#0c6254')
    draw()
  }
  function dispose() {
    resize.disconnect()
    orbit.removeEventListener('change', draw)
    orbit.dispose()
    const geometries = new Set<BufferGeometry>()
    const materials = new Set<Material>()
    scene.traverse(object => {
      if (object instanceof Mesh || object instanceof GridHelper) {
        geometries.add(object.geometry)
        const group = Array.isArray(object.material) ? object.material : [object.material]
        group.forEach(material => materials.add(material))
      }
    })
    geometries.forEach(geometry => geometry.dispose())
    materials.forEach(material => material.dispose())
    renderer.dispose()
    renderer.forceContextLoss()
    renderer.domElement.remove()
  }
  return { update, draw, reset: () => orbit.reset(), dispose }
}
