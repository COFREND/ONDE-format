# Open NDE File Format specification - Version 0.9.2

<img src="../images/media/COFREND_EPRI_banner.png" alt="drawing" width="400"/>

# Generalities

## Preamble

The ONDE (**Open Non Destructive Evaluation**) format results from a joint initiative by COFREND and EPRI to define a
specification of open and efficient NDE format in order to facilitate interoperability between software and to ensure
the ability to read the data in the long term.
This document is therefore a technical proposal to facilitate the establishment of a neutral and open format that can
be a good candidate for a wide standardization effort.

The objective that was assigned to this file format is to store NDE raw data, from ultrasonic testing (UT) and eddy
current testing (ET), to be able to:

* (re)analyse it, including the NDE metadata required for report generation, or
* (re)use it for further data processing, or
* achieve interoperability between acquisition systems and analysis software.

The objective is neither to be able to (re)produce an acquisition setup nor to (re)create a
simulation configuration from the NDE data file alone. We define as raw data the data which is produced by
the acquisition system:

* for UT: Ascans, TFM images…;
* for ET: complex values for each frequency, encoder data for each point, filtered data, Cscan reconstructions.

At this stage, it was decided to stick to the data acquired and the information that is necessary to
perform an analysis. With a few exceptions, we did not add the information that is related to the analysis procedure
itself (information related to the display, palette, etc…). This will be addressed in future stages (information
related to analysis, reporting…).

- The Working Group has analysed several existing contributions as a working
  basis to define an open and standardized file format for ultrasonic
  and eddy current testing. Formats coming from organisations (ECUF, MFMC, DICONDE, ANDE) and
  commercial products (EVIDENT, TPAC, EDDYFI, SONATEST, CIVA) have been
  studied. It was decided that the format would be based on the HDF5 framework,
  chosen for its well-established software ecosystem and its efficiency. The
  format proposal makes technical choices akin to those of the MFMC and ECUF
  format, and extends their possibilities in order to accommodate for a larger
  range of specimen geometries and types of data that are commonly encountered
  and were absent of the MFMC and ECUF specifications. In order to facilitate
  the migration from MFMC to ONDE, a compatibility with MFMC 2.0 specification
  has been added to the present specification. The eddy current part of the
  format derives from the ultrasonic one: it reuses the classes that are common
  to both techniques (component, trajectories, setup, datasets) and adds the
  classes that are specific to eddy current testing (eddy current probes,
  sensor groups, acquisition groups, data processing).

- The format aims at finding the best compromise between two approaches: a very generic one with
  essentially raw geometric descriptions and an NDT oriented one with a representation of the objects familiar to the
  engineers. Considering that the transformation from NDT objects to the generic representation was straightforward, it
  was decided to systematically keep the generic representation and to allow to complement this representation with
  optional fields describing the objects in order to facilitate advanced analysis and visualisation. This approach was
  essentially adopted for three objects, namely the probe, the trajectory and the setup of the electronic settings
  (focal laws for UT, acquisition groups for ET).

- From an HDF5 structure perspective, architecture (flat or hierarchical) is not imposed. The relations between HDF5
  groups are translated into HDF5 references. The location of the HDF5 groups in the file is left open to the discretion
  of the implementor.
  The names of the groups are not imposed, the semantics of the group being defined by the mandatory ONDE:TYPE attribute.
  Only ONDE:FILETYPE and ONDE:VERSION at hdf5 root level have a location that is imposed in the file.
  In order to allow the proposed file format to coexist with other hdf5 file formats, the raw data (arrays of signals or
  array of images which typically represents the vast majority of the file weight) can be anywhere
  in the file structure.

- All quantities are defined with SI units. Units are therefore expressed in meters, kilograms,
  seconds. However, degrees are used instead of radians.
  Eddy current values themselves have no physical unit: they are expressed in the binary unit of the acquisition
  system, and all operations on them use this unit (for instance, an offset is specified in bits).

- Fields are either mandatory or optional. Some optional fields can be derived from other data when they are absent;
  in that case, the rule used to derive them is given in the field description.

- The formal Single Source of Truth for the data model is defined via YAML files, which are compiled to generate this
  documentation. A unified CSV export is also provided (see [ONDE_fields.csv](ONDE_fields.csv)). This CSV file is
  provided for simplified use in automated tooling where the individual YAML files may become too cumbersome for quick
  import or validation purposes.

## Tables legend

In the following sections, the data structure is described by blocks presented in tables.

Hereafter, when pointing to ECUF and MFMC, we refer to MFMC specification document 2.0.0b[^1] and ECUF 1.0[^2].

**Variables used in structure definition:**

Definitions common to all modalities

- Specimen -- object which is the subject of the inspection;
- Frame -- position and orientation of a given object related to an acquisition;
- DataFrame -- a collection of coherent data obtained for a particular triggering event (UT) or probe position (ET),
  consisting of one of the following:
    - for UT: Ascans obtained using different transmit and receive focal laws for each Ascan;
    - for UT: reconstructed images corresponding to specific reconstruction zones;
    - for ET: demodulated data obtained using different emitter and receiver combinations for each excitation frequency;
    - scalar data (peak-related or corresponding to particular post-treatments);
- Dataset -- a collection of dataframes in which all acquisition parameters are fixed from one dataframe to another;
- Trajectory -- set of frames representing the different position of a device;
- Acquisition grid -- particular trajectory corresponding to a cartesian grid located at the surface of a plane or
  cylindrical component.

Encoder data (or equivalent temporal data or rotation synchronisation) are stored in the trajectory classes, for all
modalities.

Definitions specific to UT (derived from MFMC 2.0.0b specification)

- Ultrasonic Element -- an ultrasonic transduction device that can be excited through an electric signal externally
  driven and/or that can reversely convert ultrasound into a signal;
- Ultrasonic Probe -- a collection of ultrasonic elements that are assembled together so that their relative positions
  and orientations are fixed during the acquisition process -- note that probes that possess the ability to adapt to the
  surface during the acquisition are not handled in this version of the specification;
- Probe Element Combination (PEC) -- the system used within an MFMC structure to identify a specific element in a
  specific probe, comprising an HDF5 reference to the probe group and the index of an element in that probe;
- Focal law -- a set of instructions that specify how one or more PECs are used together;
- Transmit focal law -- a focal law relating to transmission of ultrasound from one or more PECs;
- Receive focal law -- a focal law relating to reception of ultrasound from one or more PECs;
- A-Scan -- a time-domain, ultrasonic signal (comprising amplitude measurements regularly sampled in time at a specified
  sampling frequency) that is recorded for a combination of transmit focal law and receive focal law; this can be used
  to represent both summed signals and elementary channels;
- Ultrasonic time -- timescale over which an individual ultrasonic A-scan is recorded, which is assumed to be
  instantaneous compared to timescale associated with mechanical movement of probes;
- Propagation line -- string of connected segments representing the ultrasonic propagation for a given focal law;
- Image zone -- 2D or 3D regular cartesian grid used to define the reconstruction points creating the images during a
  TFM or PWI-like acquisition.

Definitions specific to ET

- ET data point -- a demodulated complex number (operating point) obtained at one frequency;
- Eddy current sensor -- an abstraction of a measurement channel of the probe, not a physical coil. A sensor is the
  source of one signal at a given frequency; it can be made of one coil (absolute measurement) or of several coils
  combined by the instrument (for instance two coils in opposition for a differential measurement). The position of a
  sensor is the position of its zone of maximum sensitivity, not the position of its coil(s);
- Sensor group -- a collection of sensors of the same probe, with a common topology (planar, cylindrical or
  3D) and measured in the same way, which gives coherent data. The same coils can be used by several sensor groups:
  for instance, the absolute and the differential measurements made with the two coils of a bobbin probe are two
  sensor groups;
- Eddy current probe -- a collection of sensor groups that are assembled together; as for ultrasonic probes, the
  deformation of the probe and of each sensor during the acquisition is not tracked;
- Acquisition group -- the electronic setup (frequency, probe drive, gain, measurement rate) applied to one sensor group
  at one frequency; there is one acquisition group per frequency and sensor group (an absolute and a differential
  measurement at the same frequency are therefore two acquisition groups). For data combining several frequencies
  (frequency mix), the reference frequency is the principal frequency.

Variables common to all modalities

| **Variable**  | **Description**                                                         |
|---------------|-------------------------------------------------------------------------|
| N_Probes      | Number of probes                                                        |
| N_Dataset     | Number of datasets                                                      |
| N_Prob\<m\>   | Number of probes used in m-th dataset                                   |
| N_DF\<m\>     | Number of dataframes in m-th dataset                                    |
| N_Time\<m\>   | Number of time-points per Ascan (UT) or per time signal (ET) in m-th dataset |
| N_U\<m\>      | Number of acquisition positions in the U direction for the m-th dataset |
| N_V\<m\>      | Number of acquisition positions in the V direction for the m-th dataset |
| N_bytes       | Number of bytes                                                         |

Note: for a grid-like acquisition, N_DF\<m\> = N_U\<m\> x N_V\<m\>

Variables specific to UT

| **Variable**  | **Description**                                                         |
|---------------|-------------------------------------------------------------------------|
| N_Elem\<p\>   | Number of elements of p-th probe                                        |
| N_Ascan\<m\>  | Number of Ascans per dataframe in m-th dataset                         |
| N_Comb\<k\>   | Number of probe/element combinations used in k-th focal law             |
| N_Points\<k\> | Number of points used to describe the k-th focal law propagation_line   |
| N_TSig\<m\>   | Number of time-points in the emission signal in the m-th dataset        |
| N_COL\<m\>    | Number of columns in the image zone for a Tscan in the m-th dataset     |
| N_ROW\<m\>    | Number of rows in the image zone for a Tscan in the m-th dataset        |
| N_PLANE\<m\>  | Number of planes in the image zone for a 3D Tscan in the m-th dataset   |

Variables specific to ET

| **Variable**              | **Description**                                                         |
|---------------------------|-------------------------------------------------------------------------|
| N_SENSOR\<g\>             | Number of sensors in the g-th sensor group (ONDE_ET_SENSOR_GROUP:SENSOR_NUMBER) |
| N_Process\<m\>            | Number of processing steps applied to the data of the m-th dataset      |

## Data Model

The data model of an ONDE file is described through fields that are grouped by blocks, each block corresponding to an NDE
concept.

```mermaid
classDiagram
    dataset <|-- ut_dataset
    ut_dataset <|-- ascan_dataset
    ut_dataset <|-- tscan_dataset
    ut_dataset <|-- cscan_dataset
    dataset "1" o-- setup
    cscan_dataset "0..1" o-- tscan_dataset: optional link to raw data
    cscan_dataset "0..1" o-- ascan_dataset: optional link to raw data
    cscan_dataset "1" o-- acquisition_grid
    cscan_dataset "0..1" o-- ut_extraction
    tscan_dataset "1" o-- ascan_dataset: elementary channels
    tscan_dataset "1" o-- ut_reconstruction_setup
    computation <|-- ut_extraction
    ut_extraction "1..2" o-- ut_gate
    setup <|-- setup_ut
    setup "1" o-- geometric_setup
    setup_ut "0..1" o-- ultrasonic_setup
    ultrasonic_setup "1..n" o-- transmit_law
    ultrasonic_setup "0..n" o-- receive_law
    ultrasonic_setup "0..1" o-- phased_array_setup
    transmit_law --> ut_probe
    receive_law --> ut_probe
    phased_array_setup --> ut_probe: emitter and receiving probes
    geometric_setup "1..n" o-- probe
    geometric_setup "1..n" o-- acquisition_trajectory
    geometric_setup "0..1" o-- component
    component <|-- plane
    component <|-- cylinder
    component <|-- 2d_cad
    component <|-- 3d_cad
    component <|-- weld
    probe <|-- ut_probe
    ut_probe "0..1" *-- ut_elements: accessory
    ut_probe <|-- mono_ut_probe
    ut_probe <|-- linear_ut_probe
    ut_probe <|-- matrix_ut_probe
    ut_probe "1" o-- coupling
    coupling <|-- direct
    coupling <|-- wedge
    coupling <|-- immersion
    wedge <|-- single_wedge
    wedge <|-- dual_wedge
    acquisition_trajectory <|-- time_trajectory
    acquisition_trajectory <|-- spatial_trajectory
    spatial_trajectory <|-- acquisition_grid
    acquisition_grid --> component: reference specimen
    phased_array_setup <|-- angle
    phased_array_setup <|-- sscan
    phased_array_setup <|-- escan
    phased_array_setup <|-- compound
    phased_array_setup <|-- fmc
    phased_array_setup <|-- pwi

```

*Figure 1a: Relationships between the different blocks in the data model for UT*

<!-- AUTO_GENERATED_DATA_MODEL:ONDE_ET -->

*Figure 1b: Relationships between the different blocks in the data model for ET*

The ONDE format introduces an inheritance mechanism in order to specify the attributes that are mandatory and optional
for a given group.
The diagrams in Figure 1a and Figure 1b explain the relationships between the different blocks in the data model in an
UML style, for UT and ET respectively. Figure 1b is generated from the class definitions of the ET modality: it shows
inheritance and references between blocks, but not accessory classes.

The data are contained in dataset blocks, which depend on the modality:

* for UT, three block types contain the data: namely, Ascan, Tscan and Cscan (peak-like) blocks. Ascans can be used
  either to describe summed signals or elementary channels data. For Cscan block, it is possible to keep the track to
  the raw data (either Tscan or Ascan) from which the Cscan data originates. For Tscan blocks, it is possible to keep
  the track to the elementary channels;
* for ET, two block types contain the data: namely, RAW and Cscan blocks. A RAW block contains the time signals of the
  sensors of one acquisition group, i.e. of one sensor group at one frequency. For Cscan block, it is possible to keep
  the track to the raw data from which the Cscan data originates. The processing applied to the data (filtering,
  frequency mixing, interpolation, median filter, standardisation, Cscan gridding) is described by a chain of
  computation blocks, each one referencing the previous one. A Cscan is either direct (as in UT, one value per probe
  position and per sensor) or reconstructed on a grid of the component surface by a gridding computation, which keeps
  one value per cell among the samples that fall in it (rotating probes, overlapping passes).

For all modalities, a link to the setup can be specified: it is attached to the raw data if it is available, to the
post-processed data (Cscan or Tscan) otherwise.

The setup description is organized in two blocks: a block specific to the modality and the geometric setup.

* For UT, the ultrasonic setup contains the description of the electronic settings, with blocks describing the
  emitter and receive laws and the phased array setup for acquisition with multielement transducers.
* For ET, the eddy current setup references one acquisition group, which contains the electronic settings applied to
  one sensor group (an array of sensors of the probe) at one frequency. Data acquired at several frequencies are
  therefore stored in several datasets, one per acquisition group; in a raw dataset, the signals of the sensors are
  stored along the first dimension, in the order of the sensor group, and the k-th time sample corresponds to the k-th
  position of the acquisition trajectory of the probe (for a grid, the U index varying fastest). Data computed from
  several acquisition groups (for instance a two-frequency mix) have a setup without acquisition group, their origin
  being given by the processing chain.

The geometric setup contains the dynamic description of the scene: inspected component, probes and acquisition
trajectories. It is possible to define different trajectories for different probes or to have probes sharing the same
trajectory, offsets retrieving the set of different probe positions from the trajectory. The material properties of
the inspected component are given, for each modality, by an accessory class of the component (ONDE_MATERIAL_UT,
ONDE_MATERIAL_ET).

## HDF5 implementation

### Relationship between the HDF5 implementation and the data model

The mechanisms used in the ONDE specification to map the data model specification to the HDF5 implementation are
described in [the data model specification](data_model.md).

### Entry points for navigating files

The blocks defined in the general structure are implemented as HDF5 groups, the
name of which is free but which have a mandatory 'ONDE:TYPE' attribute that
defines their nature. The entry points are the dataset groups, namely the groups
whose ONDE:TYPE attribute is a list starting with 'ONDE_DATASET'. The most derived
class of a dataset group depends on the modality:

- for UT: ONDE_DATASET_UT_ASCAN, ONDE_DATASET_UT_TSCAN or ONDE_DATASET_UT_CSCAN;
- for ET: ONDE_DATASET_ET_RAW or ONDE_DATASET_ET_CSCAN.

When discovering the content of a given file, the following procedure must therefore be applied:

- Read the 'ONDE:FILETYPE' and 'ONDE:VERSION' attributes at root level and verify the compatibility of the version
  number with the reader, and that the filetype attribute (which is a list/array) contains as one of its elements the string
  'ONDE_DATASET' indicating that the file is an ONDE file which contains datasets. Optionally, check to see if the file
  contains modalities supported by the reader via the presence of corresponding tags in the filetype attribute, e.g.
  'ONDE_UT' or 'ONDE_ET'.
- Read all groups in the file and identify the groups corresponding to the datasets blocks by checking
  which groups have a 'ONDE:TYPE' attribute whose value is a list starting with 'ONDE_DATASET'. This will identify all
  ONDE datasets stored in the file. The 'ONDE:TYPE' field is a list that defines the class derivation of the object
  being represented. Interpret the object based on the rightmost (most derived) class listed that you understand.
- From there interpret the contents of the HDF5 group according to references defined in the specification to retrieve
  the data arrays, the related datasets, the setup information…

## Definition of frames

### 3D Frames

Figure 2 displays the different frames and convention involved in the positioning systems. The PCF (Probe Coordinate
Frame) is the frame that is related to a specific probe or set of probes. It can be arbitrarily chosen to be centered
along the index point, the carrier system, etc., and depending on the modality, along the piezoelectric cell or the
Probe Center Separation for TOFD systems (UT), or along one of the sensor centers (ET).
Through a rigid-body offset, it is related to the Trajectory Frame (TF), which for a given position is defined in
relation to the Reference Frame. The list of these positions is defined in an Acquisition Trajectory block.

The components frames are defined in the Reference Frame.

![Different frames and convention involved in the positioning systems](../images/media/frames_conventions.png "Figure 2")

*Figure 2: Different frames and convention involved in the positioning systems*

In the document, it was chosen to define the transformation between two frames in the shape of a vector consisting of 7
values: 3 for the offset in terms of x,y,z directions, 4 for the rotation defining the frame expressed in terms of
quaternions. The definition of rotations through quaternions was chosen because of its compactness and the absence of
ambiguity (as opposed to Euler angles which require defining an ordering of the directions).

The Wikipedia pages related to quaternion and rotation matrices provide formulae for the transition from the quaternion
shape to rotation matrices and the reverse operation: <https://en.wikipedia.org/wiki/Rotation_matrix#Quaternion>.

Throughout the document, a frame is provided for the following objects:

- The specimen frame;
- The trajectory frames (a frame for each position in the trajectory);
- The probe coordinate frames;
- The index points;
- For UT: the elements and the TFM Zones;
- For ET: the sensor groups.

The diagrams displayed in Figure 3a and Figure 3b define the hierarchy between these frames, for UT and ET
respectively:

![Hierarchy of the frames used for the geometric representation of the objects in UT](../images/media/frames_hierarchy.png "Figure 3a")

*Figure 3a: Hierarchy of the frames used for the geometric representation of the objects in UT*

![Hierarchy of the frames used for the geometric representation of the objects in ET](../images/media/frames_hierarchy_et.svg "Figure 3b")

*Figure 3b: Hierarchy of the frames used for the geometric representation of the objects in ET*

### 2D Frames

In order to refer to frames on unfolded 2D surfaces, we introduce the following transformation: the transformation
between frame (O,u,v) and (O',u',v') is expressed in the (O,a,b) frame by the (∆a,∆b,α) triplet.

![Definition of the (∆a,∆b,α) triplet defining transformation between two 2D frames](../images/media/2d_frames_transformation.png "Figure 4")

*Figure 4: Definition of the (∆a,∆b,α) triplet defining transformation between two 2D frames*

[^1]: P. Wilcox, MFMC Specification document 2.0.0b.
[^2]: M. Dennis, ECUF Common Ultrasonic Datafile Format, 2018 EPRI Technical Report

# Acknowledgements

For its contribution to the ONDE specification, the CEA wishes to acknowledge the support of the BPI-France agency in
the framework of the DATA4INDUSTRY-X project.

# Appendix A -- conversion from quaternions to matrices

when dealing with 3D orientations, to define the quaternion corresponding to the orientation of one reference frame
relative to another, we need the following formula to calculate the components of a quaternion, q, from the elements of
a rotation matrix, R:

$q_{1} = \ \frac{1}{2}\sqrt{1 + r_{1,1} + r_{2,2} + r_{3,3}}$

$q_{2} = \ \frac{1}{2}sign (r_{3,2} - r_{2,3)}$$\sqrt{1 + r_{1,1} - r_{2,2} - r_{3,3}}$

$q_{3} = \ \frac{1}{2}sign (r_{1,3} - r_{3,1)}$$\sqrt{1 - r_{1,1} + r_{2,2} - r_{3,3}}$

$q_{4} = \ \frac{1}{2}sign (r_{2,1} - r_{1,2)}$$\sqrt{1 - r_{1,1} - r_{2,2} + r_{3,3}}$

Where

$$R\ = \ \begin{pmatrix}
r_{1,1} & r_{1,2} & r_{1,3} \\
r_{2,1} & r_{2,2} & r_{2,3} \\
r_{3,1} & r_{3,2} & r_{3,3}
\end{pmatrix}$$

If q is the unit quaternion corresponding to the rotation matrix R, then -q is the other quaternion corresponding to the
same orientation.

Similarly, if you have a unit quaternion q and want to convert it to a rotation matrix R, the formula is:

$$R\ = \ \begin{pmatrix}
2q_{1}^{2} + 2q_{2}^{2} - 1 & 2q_{2}q_{3} - 2q_{1}q_{4} & 2q_{2}q_{4} + 2q_{1}q_{3} \\
2q_{2}q_{3} + 2q_{1}q_{4} & 2q_{1}^{2} + 2q_{3}^{2} - 1 & 2q_{3}q_{4} - 2q_{1}q_{2} \\
2q_{2}q_{4} - 2q_{1}q_{3} & 2q_{3}q_{4} + 2q_{1}q_{2} & 2q_{1}^{2} + 2q_{4}^{2} - 1
\end{pmatrix}$$

*Source:[Quaternions and Rotation Sequences: A Primer with Applications to Orbits, Aerospace and Virtual Reality](https://amzn.to/2RY2lwI)
by J. B. Kuipers (Chapter 5, Section 5.14 "Quaternions to Matrices", pg. 125)*
